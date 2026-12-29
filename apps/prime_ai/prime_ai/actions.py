"""Approval of proposals. Every decision locks the chat, then the action, so it can happen only once."""

import json

import frappe
from frappe import _
from frappe.utils import add_to_date, cint, get_absolute_url, now_datetime

from prime_ai import policy
from prime_ai.tools import changes
from prime_ai.tools.registry import ToolError, error_text, log_problem

MAX_PENDING = 10


def propose(conversation: str, call: dict, proposal: dict) -> str:
	if frappe.db.count("AI Action", {"conversation": conversation, "status": "Pending"}) >= MAX_PENDING:
		raise ToolError("Too many proposals are waiting. Let the user decide on those first.")
	preview, base_modified = proposal.pop("preview"), proposal.pop("base_modified")
	minutes = cint(policy.settings().approval_minutes) or 30
	return (
		frappe.get_doc(
			{
				"doctype": "AI Action",
				"user": frappe.session.user,
				"action": proposal["action"],
				"reference_doctype": proposal["doctype"],
				"reference_name": proposal["name"],
				"status": "Pending",
				"expires_on": add_to_date(now_datetime(), minutes=minutes),
				"payload": json.dumps(proposal, ensure_ascii=False, indent=1),
				"preview": json.dumps(preview, ensure_ascii=False, indent=1),
				"base_modified": base_modified,
				"conversation": conversation,
				"tool_call_id": call["id"],
			}
		)
		.insert(ignore_permissions=True)
		.name
	)


def lock(name: str):
	"""Lock the chat first, then the action: the same order everywhere, so two requests cannot block each other."""
	row = frappe.db.get_value("AI Action", str(name), ["user", "conversation"], as_dict=True)
	if not row or row.user != frappe.session.user:
		frappe.throw(_("Proposal not found."), frappe.DoesNotExistError)
	frappe.db.commit()  # start a new transaction, so everything read after the lock is current
	frappe.db.get_value("AI Conversation", row.conversation, "name", for_update=True)
	action = frappe.get_doc("AI Action", str(name), for_update=True)
	expire(action)
	return action


def expire(action):
	if action.status == "Pending" and action.expires_on < now_datetime():
		close(action, "Expired")


def close(action, status: str, reason: str | None = None, **values):
	action.update({"status": status, "reason": reason, "decided_on": now_datetime(), **values})
	action.save(ignore_permissions=True)


def approve(name: str):
	action = lock(name)
	if action.status != "Pending":
		return action
	# If form logic commits halfway and then fails, this is what stays, and it cannot be approved again.
	close(action, "Failed", _("Saving was interrupted. Check whether the record exists before you try again."))
	frappe.db.savepoint("prime_ai_approve")
	try:
		doc, differences = changes.apply(
			json.loads(action.payload), json.loads(action.preview), action.base_modified
		)
	except Exception as e:
		if frappe.db.is_deadlocked(e) or frappe.db.is_timedout(e):
			raise  # the database undid everything; the proposal is still pending
		reason = error_text(e)
		frappe.db.rollback(save_point="prime_ai_approve")
		if not isinstance(e, frappe.ValidationError | frappe.PermissionError):
			log_problem("AI proposal could not be saved")
			reason = _("Something went wrong. The problem was logged for the administrator.")
		frappe.clear_messages()
		close(action, "Failed", reason)
	else:
		close(
			action,
			"Completed",
			reference_name=doc.name,
			differences=json.dumps(differences, ensure_ascii=False, indent=1) if differences else None,
		)
	return action


def reject(name: str, reason: str | None = None):
	action = lock(name)
	if action.status == "Pending":
		close(action, "Rejected", (reason or "").strip()[:500] or None)
	return action


def reject_all(conversation: str, reason: str):
	for name in pending(conversation):
		action = frappe.get_doc("AI Action", name, for_update=True)
		if action.status == "Pending":
			close(action, "Rejected", reason)


def pending(conversation: str) -> list[str]:
	return frappe.get_all("AI Action", {"conversation": conversation, "status": "Pending"}, pluck="name")


def for_call(conversation: str, call_id: str):
	name = frappe.db.get_value("AI Action", {"conversation": conversation, "tool_call_id": call_id})
	return frappe.get_doc("AI Action", name) if name else None


def result(action) -> dict:
	"""What the AI is told about the decision."""
	if action.status == "Completed":
		return {
			"status": "saved",
			"doctype": action.reference_doctype,
			"name": action.reference_name,
			"differences_from_proposal": json.loads(action.differences or "[]"),
		}
	return {"status": {"Failed": "not saved"}.get(action.status, action.status.lower()), "reason": action.reason}


def view(name: str) -> dict:
	"""The card as the panel draws it. The caller has checked who is asking."""
	action = frappe.get_doc("AI Action", name)
	status = action.status
	if status == "Pending" and action.expires_on < now_datetime():
		status = "Expired"
	card = json.loads(action.preview)
	if action.differences:
		card["notes"] = [
			_("{0} was saved as “{2}” instead of “{1}”.").format(d["label"], d["expected"], d["saved"])
			for d in json.loads(action.differences)
		]
	elif status != "Pending":
		card["notes"] = []
	saved = action.reference_name and (action.action == "Update" or status == "Completed")
	return {
		"name": action.name,
		"action": action.action,
		"status": status,
		"reason": action.reason,
		"record": action.reference_name if saved else None,
		"url": get_absolute_url(action.reference_doctype, action.reference_name) if saved else None,
		**card,
	}
