"""Language switching for the desk, and whether the assistant is its home screen."""

import frappe
import frappe.translate
from frappe import _


def _require_desk_user():
    user = frappe.session.user
    if user == "Guest" or frappe.db.get_value("User", user, "user_type") != "System User":
        raise frappe.PermissionError


def _check_language(language):
    if language not in ("ar", "en"):
        frappe.throw(_("Unsupported language"), frappe.ValidationError)


@frappe.whitelist(methods=["POST"])
def set_language(language: str):
    """Change the signed-in user's own language, and nothing else."""
    _require_desk_user()
    _check_language(language)
    frappe.db.set_value("User", frappe.session.user, "language", language)
    frappe.clear_cache(user=frappe.session.user)


@frappe.whitelist(methods=["GET", "POST"])
def messages(language: str):
    """All interface translations of one language, so the desk can switch without a reload."""
    _require_desk_user()
    _check_language(language)
    return frappe.translate.get_all_translations(language)


def has_assistant():
    """prime_ai is optional, so it is looked up only where it is installed."""
    if "prime_ai" not in frappe.get_installed_apps():
        return False
    return frappe.get_attr("prime_ai.policy.user_can_use")()
