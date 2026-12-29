// The assistant: a full page at /app/ai-assistant. All permission checks happen on the server; this file only
// shows results.
import { render_action } from "./action_card";

const PAGE = "ai-assistant";
const BUSY = ["Queued", "Running"];
const SPARK = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><path d="M10 3.5c.5 4.3 2.7 6.5 7 7-4.3.5-6.5 2.7-7 7-.5-4.3-2.7-6.5-7-7 4.3-.5 6.5-2.7 7-7z"/><path d="M18.5 2.5c.2 1.7 1 2.5 2.7 2.7-1.7.2-2.5 1-2.7 2.7-.2-1.7-1-2.5-2.7-2.7 1.7-.2 2.5-1 2.7-2.7zM18 15.5c.2 1.9 1.1 2.8 3 3-1.9.2-2.8 1.1-3 3-.2-1.9-1.1-2.8-3-3 1.9-.2 2.8-1.1 3-3z"/></svg>`;
const SEND = `<svg class="prime-ai-send-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 3 10 14M21 3l-7 18-4-7-7-4z"/></svg>`;
const STOP = `<svg viewBox="0 0 24 24" fill="currentColor" aria-hidden="true"><rect x="6" y="6" width="12" height="12" rx="2"/></svg>`;
const call = (method, args = {}, type = "POST") =>
	frappe.xcall(`prime_ai.api.${method}`, args, type);

// The record or list the user came from, so "this invoice" means something to the assistant.
let opened_from = null;

function remember_page() {
	const [view, doctype, name] = frappe.get_route() || [];
	if (view === PAGE || (!view && frappe.boot.home_page === PAGE)) return;
	opened_from = view === "Form" ? { doctype, name } : view === "List" ? { doctype } : null;
}

class PrimeAI {
	constructor(page) {
		this.page = page;
		this.conversation = null;
		this.status = "Idle";
		this.make();
		$(page).on("show", () => this.on_show());
		// prime_ui changes the language without a page reload
		$(document).on("pui:language", () => {
			this.relabel();
			this.visible ? this.redraw() : (this.stale = true);
		});
		frappe.realtime.on("prime_ai", (event) => this.on_event(event));
	}

	get visible() {
		return frappe.container.page === this.page;
	}

	make() {
		this.root = $(`<section class="prime-ai">
			<div class="prime-ai-head">
				<strong class="ellipsis" dir="auto"></strong>
				<button type="button" class="btn btn-sm btn-default" data-do="new"></button>
				<button type="button" class="btn btn-sm btn-default" data-do="history"></button>
			</div>
			<div class="prime-ai-body" role="log" aria-live="polite" tabindex="0"></div>
			<div class="prime-ai-status text-muted" hidden></div>
			<form class="prime-ai-form">
				<textarea class="form-control" rows="2" dir="auto" maxlength="8000"></textarea>
				<button type="submit" class="btn btn-primary">${SEND}</button>
				<button type="button" class="btn btn-default" data-do="stop" hidden>${STOP}</button>
			</form>
			<div class="prime-ai-examples"></div>
		</section>`).appendTo(this.page);
		this.body = this.root.find(".prime-ai-body");
		this.examples = this.root.find(".prime-ai-examples");
		this.input = this.root.find("textarea");
		this.title = this.root.find("strong");
		this.root.find('[data-do="new"]').on("click", () => {
			this.start_new();
			this.input.trigger("focus");
		});
		this.root.find('[data-do="history"]').on("click", () => this.show_history());
		this.root.find('[data-do="stop"]').on("click", () => this.stop());
		this.root.find("form").on("submit", (e) => {
			e.preventDefault();
			this.send();
		});
		// An empty box follows the page direction; typed text sets its own.
		this.input.on("input change", () => {
			const text = this.input.val();
			this.input.attr("dir", text ? "auto" : document.documentElement.dir || "ltr");
			this.root.find('[type="submit"]').prop("disabled", !text.trim());
		});
		this.input.on("keydown", (e) => {
			e.stopPropagation(); // keep Desk shortcuts away while typing
			if (e.key === "Enter" && !e.shiftKey && !e.originalEvent.isComposing) {
				e.preventDefault();
				this.send();
			}
		});
		this.relabel();
		this.start_new();
	}

	relabel() {
		const name = (selector, text) => this.root.find(selector).attr({ title: text, "aria-label": text });
		this.root.attr("aria-label", __("AI Assistant"));
		const placeholder = __("Ask about your data, or ask for a new record…");
		this.input.attr({ placeholder, "aria-label": placeholder }).trigger("change");
		this.root.find('[data-do="new"]').text(__("New chat"));
		this.root.find('[data-do="history"]').text(__("Chats"));
		name('[data-do="stop"]', __("Stop"));
		name('[type="submit"]', __("Send"));
		if (this.visible) frappe.utils.set_title(__("AI Assistant"));
	}

	on_show() {
		frappe.utils.set_title(__("AI Assistant"));
		if (this.stale) this.redraw();
		else if (this.conversation) this.scroll(true); // a hidden page forgets how far it was scrolled
		// on a touch screen this would open the keyboard over the page
		if (window.matchMedia("(pointer: fine)").matches) this.input.trigger("focus");
	}

	/** Draw again from the server: the language changed, or messages came while the page was hidden. */
	redraw() {
		this.stale = false;
		if (this.conversation) return this.open(this.conversation);
		if (this.busy) return; // the first message is still being sent
		return this.listing ? this.show_history() : this.start_new();
	}

	// --- chats
	start_new() {
		this.conversation = null;
		this.listing = false;
		this.title.text("");
		this.body.empty();
		const examples = [
			__("How many open leads do we have, by source?"),
			__("Show unpaid sales invoices from this month"),
			__("Create a new lead"),
		];
		const welcome = $(`<div class="prime-ai-welcome"><h1></h1><p class="text-muted"></p></div>`).appendTo(this.body);
		welcome.find("h1").text(__("How can I help you?"));
		welcome.find("p").text(__("I can find records, answer questions about your data, and prepare new records for your approval."));
		this.set_empty(true);
		for (const text of examples) {
			$(`<button type="button" class="btn btn-default btn-sm" dir="auto"></button>`)
				.text(text)
				.on("click", () => this.input.val(text).trigger("change").trigger("focus"))
				.appendTo(this.examples);
		}
		this.set_status("Idle");
	}

	/** An empty chat has its text box in the middle of the page, with examples below it. */
	set_empty(empty) {
		this.root.toggleClass("prime-ai-empty", empty);
		this.examples.empty();
	}

	async show_history() {
		const chats = await call("get_conversations", {}, "GET");
		this.conversation = null;
		this.listing = true;
		this.set_status("Idle");
		this.title.text(__("Chats"));
		this.set_empty(false);
		this.body.empty();
		if (!chats.length) this.body.append($(`<p class="text-muted"></p>`).text(__("No chats yet.")));
		for (const chat of chats) {
			const row = $(`<div class="prime-ai-chat">
				<button class="btn-reset" data-do="open"><span class="ellipsis" dir="auto"></span><small class="text-muted"></small></button>
				<button class="btn btn-xs btn-default" data-do="delete">✕</button></div>`).appendTo(this.body);
			row.find("span").text(chat.title);
			row.find("small").text(frappe.datetime.prettyDate(chat.last_activity));
			row.find('[data-do="open"]').on("click", () => this.open(chat.name));
			row.find('[data-do="delete"]')
				.attr("aria-label", __("Delete this chat"))
				.on("click", () =>
					frappe.confirm(__("Delete this chat? This cannot be undone."), async () => {
						await call("delete_conversation", { conversation: chat.name });
						row.remove();
					})
				);
		}
	}

	async open(name) {
		this.conversation = name;
		const chat = await call("get_conversation", { conversation: name }, "GET");
		if (this.conversation !== name) return;
		this.title.text(chat.title);
		this.listing = false;
		this.set_empty(false);
		this.clear_draft();
		this.body.empty();
		chat.messages.forEach((m) => this.add_message(m));
		this.set_status(chat.status, chat.error);
		this.scroll(true);
	}

	async send() {
		const text = this.input.val().trim();
		if (!text || this.busy) return;
		if (!this.conversation) this.body.empty();
		this.set_empty(false);
		this.listing = false;
		this.input.val("").trigger("change");
		this.add_message({ role: "user", text });
		this.set_status("Queued");
		this.scroll(true);
		try {
			const sent = await call("send_message", { text, conversation: this.conversation, page: opened_from });
			if (!this.conversation) this.title.text(text.slice(0, 80));
			this.conversation = sent.conversation;
			this.body.find(".prime-ai-card.pending").each((_i, card) => $(card).trigger("refresh"));
		} catch (e) {
			// Frappe already shows the server's message
			this.body.find(".prime-ai-message.user").last().remove();
			this.input.val(text).trigger("change");
			this.conversation ? this.set_status("Idle") : this.start_new();
		}
	}

	async stop() {
		this.show_progress(__("Stopping…"));
		await call("stop", { conversation: this.conversation });
	}

	// --- live updates
	on_event(event) {
		if (event.conversation !== this.conversation) return;
		if (event.kind === "delta") this.show_draft(event.text);
		if (event.kind === "step") this.show_progress(event.label + "…");
		if (event.kind === "message") this.fetch_message(event.name);
		if (event.kind === "status") this.set_status(event.status, event.error);
	}

	async fetch_message(name) {
		// charts cannot be drawn on a hidden page, so it is redrawn when the user returns
		if (!this.visible) return void (this.stale = true);
		const chat = await call("get_conversation", { conversation: this.conversation, message: name }, "GET");
		if (chat.name !== this.conversation) return;
		chat.messages.forEach((m) => this.add_message(m));
	}

	show_draft(text) {
		// Plain text while it arrives; the server's cleaned version replaces it when complete.
		if (!this.draft) {
			this.draft = $(`<div class="prime-ai-message assistant" dir="auto"></div>`).appendTo(this.body);
		}
		this.draft.text(text);
		this.scroll();
	}

	clear_draft() {
		this.draft?.remove();
		this.draft = null;
	}

	show_progress(text) {
		this.root.find(".prime-ai-status").prop("hidden", !text).text(text || "");
	}

	set_status(status, error) {
		this.status = status;
		this.busy = BUSY.includes(status);
		this.root.find('[type="submit"]').prop("hidden", this.busy);
		this.root.find('[data-do="stop"]').prop("hidden", !this.busy);
		this.show_progress(
			this.busy ? __("Thinking…") : status === "Waiting for Approval" ? __("Waiting for your approval") : ""
		);
		if (!this.busy) this.clear_draft();
		this.body.find(".prime-ai-error").remove();
		if (status === "Failed") {
			$(`<div class="prime-ai-error" dir="auto"></div>`).text(error || __("Something went wrong.")).appendTo(this.body);
			this.scroll();
		}
		// Live updates can be lost, so check the saved chat now and then while waiting.
		clearInterval(this.timer);
		if (this.busy) this.timer = setInterval(() => this.check(), 6000);
	}

	async check() {
		const name = this.conversation;
		if (!name) return;
		const after = Math.max(0, ...this.body.find("[data-seq]").get().map((el) => +el.dataset.seq));
		const chat = await call("get_conversation", { conversation: name, after }, "GET");
		if (name !== this.conversation || !this.busy) return;
		if (this.visible) chat.messages.forEach((m) => this.add_message(m));
		else if (chat.messages.length) this.stale = true;
		if (!BUSY.includes(chat.status)) this.set_status(chat.status, chat.error);
	}

	// --- messages
	add_message(message) {
		if (message.name && this.body.find(`[data-name="${CSS.escape(message.name)}"]`).length) return;
		if (message.role === "user" && message.name) this.body.find(".prime-ai-message.user:not([data-name])").remove();
		if (message.role === "assistant") this.clear_draft();
		const row = $(`<div class="prime-ai-message" dir="auto"></div>`);
		if (message.role !== "card") row.addClass(message.role); // "card" is a Bootstrap class, white in dark mode
		if (message.name) row.attr({ "data-name": message.name, "data-seq": message.seq });
		if (message.role === "user") row.text(message.text);
		else if (message.html) row.html(message.html); // cleaned on the server
		const display = message.display || {};
		if (display.action) render_action(row, display.action, this);
		if (display.steps) {
			$(`<div class="prime-ai-steps text-muted"></div>`).text(display.steps.join(" · ")).appendTo(row);
		}
		if (row.contents().length) row.appendTo(this.body);
		this.scroll();
	}

	scroll(force) {
		const el = this.body[0];
		if (force || el.scrollHeight - el.scrollTop - el.clientHeight < 200) el.scrollTop = el.scrollHeight;
	}
}

// The button in Desk's top bar
function add_button() {
	const item = $(`<li class="nav-item prime-ai-button"><a class="nav-link text-muted" href="/app/${PAGE}">${SPARK}<span></span></a></li>`);
	const link = item.find("a");
	const relabel = () => {
		const title = __("AI Assistant");
		link.attr({ title, "aria-label": title }).find("span").text(__("AI"));
	};
	const mark = () => {
		const [view] = frappe.get_route() || [];
		const here = view === PAGE || (!view && frappe.boot.home_page === PAGE);
		here ? link.attr("aria-current", "page") : link.removeAttr("aria-current");
	};
	relabel();
	$("header .navbar-nav").last().prepend(item);
	$(document).on("pui:language", relabel);
	frappe.router.on("change", mark);
}

if (frappe.boot.prime_ai?.available) {
	// a page that lives in the browser only, so there is no Page record to migrate
	frappe.standard_pages[PAGE] = () => {
		const page = frappe.container.add_page(PAGE);
		frappe.prime_ai = new PrimeAI(page);
	};
	$(document).on("app_ready", () => {
		add_button();
		frappe.router.on("change", remember_page);
	});
}
