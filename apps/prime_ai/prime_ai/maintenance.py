import frappe
from frappe.utils import add_days, now_datetime


def delete_old_conversations():
	"""Delete chat text after the retention period. AI Usage Log is kept as the audit trail."""
	days = frappe.db.get_single_value("AI Settings", "retention_days")
	if not days:
		return
	old = frappe.get_all(
		"AI Conversation", filters={"last_activity": ("<", add_days(now_datetime(), -days))}, pluck="name"
	)
	for name in old:
		delete_conversation(name)
		frappe.db.commit()


def delete_conversation(name: str):
	for file in frappe.get_all(
		"File", filters={"attached_to_doctype": "AI Conversation", "attached_to_name": name}, pluck="name"
	):
		frappe.delete_doc("File", file, ignore_permissions=True, force=True)
	frappe.db.delete("AI Message", {"conversation": name})
	frappe.db.delete("AI Conversation", {"name": name})
