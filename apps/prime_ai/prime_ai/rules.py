"""Rules of this company's forms that exist only in browser scripts, repeated here for the assistant."""

import frappe
from frappe import _

from prime_ai.tools.registry import ToolError


def check(doc):
	"""Raise ToolError when a proposed record breaks a form rule."""
	if doc.doctype == "Lead" and doc.source and doc.has_value_changed("source"):
		# Client script "Channels": only enabled sources are offered.
		if frappe.get_meta("Lead Source").has_field("custom_enabled") and not frappe.db.get_value(
			"Lead Source", doc.source, "custom_enabled"
		):
			raise ToolError(f"Lead Source '{doc.source}' is not enabled. Choose one with custom_enabled = 1.")


def notes(doc, is_new: bool) -> list[str]:
	"""What approving will cause, in words for the user."""
	result = []
	if doc.meta.is_submittable:
		result.append(_("This is saved as a draft. You submit it yourself."))
	elif is_new:
		result.append(_("This has no draft stage. It is live as soon as you approve."))
	else:
		result.append(_("The change is live as soon as you approve."))

	if doc.doctype == "Leave Application" and doc.leave_approver and doc.status == "Open":
		if frappe.db.get_single_value("HR Settings", "send_leave_notification"):
			result.append(_("An email will be sent to the leave approver, {0}.").format(doc.leave_approver))
	if doc.doctype == "Lead" and is_new:
		if frappe.db.get_single_value("CRM Settings", "auto_creation_of_contact"):
			result.append(_("A Contact is created as well."))

	events = ["New", "Save"] if is_new else ["Save", "Value Change"]
	for name in frappe.get_all(
		"Notification", {"document_type": doc.doctype, "enabled": 1, "event": ("in", events)}, pluck="name"
	):
		result.append(_("The automatic notification “{0}” may be sent.").format(name))
	if frappe.db.exists("Webhook", {"webhook_doctype": doc.doctype, "enabled": 1}):
		result.append(_("Another connected system may be informed (webhook)."))
	return result
