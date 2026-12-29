import frappe


def execute():
	"""The model moved into model_config.py, so sites that had it on screen drop it."""
	frappe.delete_doc("DocType", "AI Model", force=True, ignore_missing=True)
	frappe.db.delete("Singles", {"doctype": "AI Settings", "field": "active_model"})
