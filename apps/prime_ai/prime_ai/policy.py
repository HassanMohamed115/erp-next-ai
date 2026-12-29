"""What the assistant may touch. Applies on top of the user's own permissions, never instead of them."""

import frappe
from frappe import _

# Blocked for everyone, including Administrator, whatever AI Settings says.
BLOCKED_MODULES = {
	"Automation",
	"Core",
	"Custom",
	"Data Migration",
	"Desk",
	"Email",
	"Integrations",
	"Prime AI",
	"Printing",
	"Website",
	"Workflow",
}
ALLOWED_EXCEPTIONS = {"ToDo", "Event", "Note"}  # harmless records that live in the Desk module

HIDDEN_FIELDTYPES = {"Password", "Signature", "HTML", "Button", "Code"}


class NotAllowed(frappe.PermissionError):
	pass


def settings():
	return frappe.get_cached_doc("AI Settings")


def is_blocked(doctype: str) -> bool:
	if doctype in ALLOWED_EXCEPTIONS:
		return False
	meta = frappe.get_meta(doctype)
	return bool(meta.module in BLOCKED_MODULES or meta.issingle or meta.istable or meta.is_virtual)


def user_can_use(user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Guest" or not settings().enabled:
		return False
	return bool({row.role for row in settings().allowed_roles} & set(frappe.get_roles(user)))


def check_access():
	if not user_can_use():
		frappe.throw(_("The AI assistant is not available for your account."), NotAllowed)


def allowed_doctypes(action: str = "read") -> list[str]:
	"""Types enabled in AI Settings for `read`, `create` or `update`, minus the blocked ones."""
	return [
		row.document_type
		for row in settings().allowed_doctypes
		if row.get(f"allow_{action}") and not is_blocked(row.document_type)
	]


def check_doctype(doctype: str, action: str = "read"):
	if doctype not in allowed_doctypes(action):
		frappe.throw(
			_("The assistant may not {0} {1} records.").format(_(action), _(str(doctype))), NotAllowed
		)
	permission = {"read": "read", "create": "create", "update": "write"}[action]
	if not frappe.has_permission(doctype, permission):
		frappe.throw(
			_("You do not have permission to {0} {1} records.").format(_(action), _(doctype)), NotAllowed
		)


def month_spend(user: str) -> float:
	start = frappe.utils.get_first_day(frappe.utils.nowdate())
	total = frappe.db.get_value(
		"AI Usage Log", {"user": user, "creation": (">=", start)}, "sum(cost) as total"
	)
	return float(total or 0)


def check_budget(user: str | None = None):
	limit = settings().monthly_limit_usd or 0
	if limit and month_spend(user or frappe.session.user) >= limit:
		frappe.throw(_("You have reached this month's AI limit. Please contact your administrator."), NotAllowed)
