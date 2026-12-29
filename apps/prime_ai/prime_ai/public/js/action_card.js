// Approval cards. Values arrive as text and are only ever inserted as text.
import { table } from "./table";

const call = (method, args, type = "POST") => frappe.xcall(`prime_ai.api.${method}`, args, type);

// a function, because the language can change while Desk is open
const statuses = () => ({
	Pending: ["orange", __("Waiting for your approval")],
	Completed: ["green", __("Saved")],
	Rejected: ["gray", __("Rejected")],
	Expired: ["gray", __("Expired")],
	Failed: ["red", __("Not saved")],
});

export function render_action(parent, action, chat) {
	const card = $(`<div class="prime-ai-card"></div>`).appendTo(parent);
	const draw = (a) => {
		card.empty().toggleClass("pending", a.status === "Pending");
		const [color, label] = statuses()[a.status];
		const head = $(`<div class="prime-ai-card-head"><strong dir="auto"></strong><span class="indicator-pill ${color}"></span></div>`).appendTo(card);
		head.find("strong").text(a.title);
		head.find("span").text(label);
		const changes = a.action === "Update";
		const columns = [{ label: __("Field") }, ...(changes ? [{ label: __("Now") }] : []), { label: changes ? __("New") : __("Value") }];
		if (a.fields.length) {
			table(columns, a.fields.map((f) => (changes ? [f.label, f.old, f.new] : [f.label, f.new]))).appendTo(card);
		}
		for (const t of a.tables) {
			$(`<div class="prime-ai-label"></div>`).text(t.label).appendTo(card);
			table(t.columns, t.rows).appendTo(card);
		}
		if (a.notes.length) {
			const notes = $(`<ul class="prime-ai-note"></ul>`).appendTo(card);
			for (const note of a.notes) $(`<li dir="auto"></li>`).text(note).appendTo(notes);
		}
		if (a.reason) $(`<div class="prime-ai-note" dir="auto"></div>`).text(a.reason).appendTo(card);
		const foot = $(`<div class="prime-ai-card-foot"></div>`).appendTo(card);
		if (a.url) $(`<a class="btn btn-xs btn-default"></a>`).text(__("Open {0}", [a.record])).attr("href", a.url).appendTo(foot);
		if (a.status !== "Pending") return;

		const button = (text, style, run) =>
			$(`<button class="btn btn-sm ${style}"></button>`)
				.text(text)
				.on("click", async () => {
					foot.find("button").prop("disabled", true);
					try {
						await run();
					} finally {
						draw(await call("get_action", { action: a.name }, "GET"));
						chat.scroll();
					}
				})
				.appendTo(foot);
		const decide = async (method, args = {}) => {
			const chat_status = await call(method, { action: a.name, ...args });
			if (chat_status && card[0].isConnected) chat.set_status(chat_status);
		};
		button(__("Approve"), "btn-primary", () => decide("approve_action"));
		button(__("Edit"), "btn-default", () => edit(a, chat));
		button(__("Reject"), "btn-default", async () => {
			const reason = await ask_reason();
			if (reason !== null) await decide("reject_action", { reason });
		});
	};
	card.on("refresh", async () => draw(await call("get_action", { action: action.name }, "GET")));
	draw(action);
}

function ask_reason() {
	return new Promise((resolve) => {
		let reason = null;
		const dialog = new frappe.ui.Dialog({
			title: __("Reject"),
			fields: [{ fieldname: "reason", fieldtype: "Small Text", label: __("What should change? (optional)") }],
			primary_action_label: __("Reject"),
			primary_action: (values) => {
				reason = values.reason || "";
				dialog.hide();
			},
		});
		dialog.onhide = () => resolve(reason); // null when closed without deciding
		dialog.show();
	});
}

async function edit(action, chat) {
	// The user finishes in the normal form, where all form scripts run, and saves it there.
	const change = await call("edit_action", { action: action.name });
	const { doctype, name } = change;
	chat.set_status(change.status);
	await new Promise((done) => frappe.model.with_doctype(doctype, done));
	if (name) await frappe.set_route("Form", doctype, name);
	else await frappe.set_route("Form", doctype, frappe.model.get_new_doc(doctype).name);
	await frappe.after_ajax();
	const frm = cur_frm;
	for (const { field, value } of change.values) await frm.set_value(field, value);
	for (const { field, rows } of change.tables) {
		if (!name) frm.clear_table(field);
		for (const { row, values } of rows) {
			const child = row ? frm.doc[field].find((r) => r.idx === row) : frm.add_child(field);
			for (const v of values) await frappe.model.set_value(child.doctype, child.name, v.field, v.value);
		}
		frm.refresh_field(field);
	}
}
