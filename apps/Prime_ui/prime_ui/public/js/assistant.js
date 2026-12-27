// AI assistant, the screen the ERP opens on. Demo only: nothing here reads or changes any data.
(() => {
	const PAGE = "ai-assistant";
	const KEY = () => "pui-chat:" + frappe.session.user;
	// a site still in the setup wizard keeps its own home
	if (frappe.boot.home_page !== "setup-wizard") frappe.boot.home_page = PAGE;
	const on_assistant = () => !!panel && frappe.container.page === frappe.pages[PAGE];
	// Frappe turns an empty route (logo, brand, Home) into the default workspace; keep it at /app
	const make_url = frappe.router.make_url;
	frappe.router.make_url = function (params) {
		if (frappe.boot.home_page === PAGE && !params.length) return "/app";
		return make_url.call(this, params);
	};
	let panel;
	let messages = [];

	// MOCK service: replace with the real assistant call. It must stay the only place that answers.
	const ask = (text) =>
		new Promise((resolve) => {
			setTimeout(() => {
				const kind = /delete|remove|احذف|حذف/i.test(text)
					? "delete"
					: /update|change|edit|عدل|تعديل/i.test(text)
						? "update"
						: /create|add|new|أضف|انشئ|أنشئ|جديد/i.test(text)
							? "create"
							: null;
				const reply = kind
					? __("Here is what I would suggest. Sample data for illustration only.")
					: __("The assistant is not connected yet. This is a demo reply.");
				resolve({ role: "assistant", text: reply, action: kind });
			}, 700);
		});

	const SEND_ICON =
		'<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M21 3 10 14M21 3l-7 18-4-7-7-4z"/></svg>';

	const LABELS = () => ({ create: __("Create a task"), update: __("Update a task"), delete: __("Delete a task") });

	const node = (tag, className, text) => $(`<${tag}></${tag}>`).addClass(className).text(text || "");
	const button = (className, text) => node("button", className, text).attr("type", "button");

	function save() {
		sessionStorage.setItem(KEY(), JSON.stringify(messages));
	}

	function action_card(message) {
		const card = node("div", "pui-ai-card").toggleClass("danger", message.action === "delete");
		card.append(node("strong", "", LABELS()[message.action]), node("div", "", __("Sample task")));
		if (message.result) return card.append(node("p", "", message.result));
		const row = node("div", "pui-ai-row");
		const review = button("pui-ai-chip", __("Review"));
		review.on("click", () => {
			const confirm = button("pui-ai-chip primary", __("Confirm"));
			const cancel = button("pui-ai-chip", __("Cancel"));
			const finish = (result) => {
				message.result = result;
				save();
				render();
			};
			// mock: confirming never claims that something happened
			confirm.on("click", () => finish(__("Demo only: nothing was changed.")));
			cancel.on("click", () => finish(__("Cancelled.")));
			row.empty().append(confirm, cancel);
			if (message.action === "delete") card.append(node("p", "", __("This would delete the record.")));
		});
		return card.append(row.append(review));
	}

	function render(typing) {
		const log = panel.find(".pui-ai-log").empty();
		panel.toggleClass("pui-ai-empty", !messages.length);
		if (!messages.length) log.append(node("p", "pui-ai-welcome", __("How can I help you?")));
		messages.forEach((message) => {
			log.append(node("div", "pui-ai-msg " + message.role, message.text));
			if (message.action) log.append(action_card(message));
		});
		if (typing) log.append(node("div", "pui-ai-msg assistant pui-ai-typing", "•••"));
		log.scrollTop(log[0].scrollHeight);
	}

	let waiting = false;
	async function send(text) {
		text = text.trim();
		if (!text || waiting) return;
		waiting = true;
		messages.push({ role: "user", text });
		save();
		render(true);
		const reply = await ask(text);
		waiting = false;
		messages.push(reply);
		save();
		render();
	}

	function build(parent) {
		messages = JSON.parse(sessionStorage.getItem(KEY()) || "[]");
		panel = $(`<section class="pui-ai-panel">
			<div class="pui-ai-log" aria-live="polite"></div>
			<form><textarea rows="2"></textarea></form>
			<div class="pui-ai-spacer"></div>
		</section>`);
		// set before the first paint, so opening the page does not animate
		panel.toggleClass("pui-ai-empty", !messages.length);
		panel.attr("aria-label", __("AI Assistant"));
		const input = panel.find("textarea").attr({ placeholder: __("Type a message"), "aria-label": __("Type a message") });
		// inside the message box, and only there while there is something to send
		const send_button = button("pui-ai-chip primary pui-ai-send")
			.attr({ title: __("Send"), "aria-label": __("Send"), hidden: true })
			.html(SEND_ICON);
		const sync_send = () => send_button.prop("hidden", !input.val().trim());
		const submit = () => {
			const text = input.val();
			if (waiting || !text.trim()) return;
			input.val("").trigger("focus");
			sync_send();
			send(text);
		};
		input.on("input", sync_send);
		panel.find("form").append(send_button.on("click", submit));
		input.on("keydown", (e) => {
			if (e.key === "Enter" && !e.shiftKey && !e.originalEvent.isComposing) {
				e.preventDefault();
				submit();
			}
		});
		$(parent).append(panel);
	}

	function show() {
		render();
		panel.find("textarea").trigger("focus");
		frappe.utils.set_title(__("AI Assistant"));
	}

	function open() {
		if (on_assistant()) return panel.find("textarea").trigger("focus");
		frappe.set_route(PAGE);
	}

	// a page that lives in the browser only, so there is no Page record to migrate
	frappe.standard_pages[PAGE] = () => {
		const page = frappe.container.add_page(PAGE);
		build(page);
		$(page).on("show", show);
	};

	frappe.provide("frappe.prime_ui");
	frappe.prime_ui.open_assistant = open;
})();
