"""Endpoints for the assistant page. Every one checks access and that the chat belongs to the caller."""

import json

import frappe
from frappe import _
from frappe.utils import cint, now_datetime, time_diff_in_seconds

from prime_ai import actions, maintenance, policy, render

MAX_MESSAGE = 8000
BUSY = ("Queued", "Running")


def own_chat(conversation: str, lock: bool = False):
	chat = frappe.db.get_value(
		"AI Conversation",
		str(conversation),
		["name", "owner", "status", "run_id", "last_activity", "title", "error"],
		as_dict=True,
		for_update=lock,
	)
	if not chat or chat.owner != frappe.session.user:
		frappe.throw(_("Chat not found."), frappe.DoesNotExistError)
	return chat


def is_busy(chat) -> bool:
	"""A chat whose job died without reporting is treated as free again."""
	from prime_ai.agent import loop

	if chat.status not in BUSY:
		return False
	return time_diff_in_seconds(now_datetime(), chat.last_activity) < loop.time_limit() + 2 * loop.MARGIN


@frappe.whitelist(methods=["POST"])
def send_message(text: str, conversation: str | None = None, page: str | dict | None = None):
	from prime_ai.agent import history, loop, prompt
	from prime_ai.tools import registry

	policy.check_access()
	policy.check_budget()
	text = (text or "").strip()
	if not text:
		frappe.throw(_("Please write a message."))
	if len(text) > MAX_MESSAGE:
		frappe.throw(_("The message is too long. The limit is {0} characters.").format(MAX_MESSAGE))

	if conversation:
		frappe.db.commit()  # start a new transaction, so everything read after the lock is current
		chat = own_chat(conversation, lock=True)
		if is_busy(chat):
			frappe.throw(_("The assistant is still working on your last message."))
	else:
		chat = frappe.get_doc(
			{
				"doctype": "AI Conversation",
				"title": " ".join(text.split())[:80],
				"instructions": prompt.instructions(),
				"status": "Idle",
				"last_activity": now_datetime(),
			}
		).insert(ignore_permissions=True)

	moved_on = "The user moved on before this was finished."
	actions.reject_all(chat.name, _("You continued the chat without deciding."))
	for call in history.open_calls(history.load(chat.name)):
		action = actions.for_call(chat.name, call["id"])
		result = actions.result(action) if action else {"cancelled": moved_on}
		history.add_result(chat.name, call, registry.to_text(result))
	history.add_user(chat.name, prompt.user_message(text, clean_page(page)), text)
	loop.start(chat.name)
	return {"conversation": chat.name}


def clean_page(page) -> dict | None:
	"""The browser says which page the user came from. Pass on only names that exist, never free text."""
	try:
		page = json.loads(page) if isinstance(page, str) else page
	except ValueError:
		return None
	if not isinstance(page, dict) or page.get("doctype") not in policy.allowed_doctypes("read"):
		return None
	name = page.get("name")
	if not (isinstance(name, str) and frappe.db.exists(page["doctype"], name)):
		name = None
	return {"doctype": page["doctype"], "name": name}


@frappe.whitelist(methods=["POST"])
def stop(conversation: str):
	from prime_ai.agent import loop

	chat = own_chat(conversation)
	if chat.status in BUSY:
		loop.request_stop(chat.name, chat.run_id)


@frappe.whitelist()
def get_conversations(limit: int = 30):
	policy.check_access()
	return frappe.get_all(
		"AI Conversation",
		filters={"owner": frappe.session.user},
		fields=["name", "title", "status", "last_activity"],
		order_by="last_activity desc",
		limit=min(cint(limit), 100),
	)


@frappe.whitelist()
def get_conversation(conversation: str, message: str | None = None, after: int = 0):
	"""The whole chat, one message of it, or the messages after a given one."""
	policy.check_access()
	chat = own_chat(conversation)
	filters = {"conversation": chat.name, "seq": (">", cint(after))}
	if message:
		filters["name"] = str(message)
	rows = frappe.get_all(
		"AI Message", filters=filters, fields=["name", "seq", "role", "text", "display", "creation"], order_by="seq asc"
	)
	return {
		"name": chat.name,
		"title": chat.title,
		"status": "Idle" if chat.status in BUSY and not is_busy(chat) else chat.status,
		"error": chat.error,
		"messages": [
			{
				"name": r.name,
				"seq": r.seq,
				"role": r.role,
				"text": r.text if r.role == "user" else None,
				"html": render.to_html(r.text) if r.role == "assistant" else None,
				"display": show(json.loads(r.display)) if r.display else None,
			}
			for r in rows
			if r.text or r.display
		],
	}


def show(display: dict) -> dict:
	return {"action": actions.view(display["action"])} if "action" in display else display


@frappe.whitelist()
def get_action(action: str):
	if frappe.db.get_value("AI Action", str(action), "user") != frappe.session.user:
		frappe.throw(_("Proposal not found."), frappe.DoesNotExistError)
	return actions.view(str(action))


@frappe.whitelist(methods=["POST"])
def approve_action(action: str):
	policy.check_access()
	return resume(actions.approve(action))


@frappe.whitelist(methods=["POST"])
def reject_action(action: str, reason: str | None = None):
	policy.check_access()
	# Without a reason there is nothing for the AI to answer, so it is not called.
	return resume(actions.reject(action, reason), call_ai=bool((reason or "").strip()))


@frappe.whitelist(methods=["POST"])
def edit_action(action: str):
	"""Close the proposal and hand its values to the browser, where the user finishes the normal form."""
	policy.check_access()
	doc = actions.lock(action)
	if doc.status != "Pending":
		frappe.throw(_("This proposal is no longer open."))
	actions.close(doc, "Rejected", _("You chose to finish it in the form."))
	return {"status": resume(doc, call_ai=False), **json.loads(doc.payload)}


def resume(action, call_ai: bool = True) -> str | None:
	"""Continue the chat once nothing is waiting any more. The chat is already locked."""
	from prime_ai.agent import loop

	status = frappe.db.get_value("AI Conversation", action.conversation, "status", for_update=True)
	if status != "Waiting for Approval" or actions.pending(action.conversation):
		return status
	if call_ai:
		loop.start(action.conversation)
		return "Queued"
	loop.set_status(action.conversation, "Idle")
	return "Idle"


@frappe.whitelist(methods=["POST"])
def delete_conversation(conversation: str):
	chat = own_chat(conversation, lock=True)
	if is_busy(chat):
		frappe.throw(_("Stop the assistant before deleting this chat."))
	maintenance.delete_conversation(chat.name)
