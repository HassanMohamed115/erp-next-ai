import frappe


def after_install():
	"""Branding that lives in single settings records, so fixtures cannot carry it."""
	settings = frappe.get_single("Website Settings")
	settings.app_name = "PRIME BRICKS"
	settings.app_logo = "/assets/prime_bricks/images/logo.jpeg"
	settings.home_page = "app"
	settings.disable_signup = 1
	settings.save(ignore_permissions=True)
