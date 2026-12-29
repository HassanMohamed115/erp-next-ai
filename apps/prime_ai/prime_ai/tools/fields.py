"""Which fields the current user may see, filter on, or set."""

import frappe
from frappe.model import no_value_fields, table_fields

from prime_ai.policy import HIDDEN_FIELDTYPES
from prime_ai.tools.registry import ToolError

STANDARD = {"name": "ID", "owner": "Created By", "creation": "Created On", "modified": "Last Updated On"}


def levels(doctype: str, permission: str) -> set:
	return set(frappe.get_meta(doctype).get_permlevel_access(permission))


def readable(doctype: str, parent: str | None = None) -> dict:
	"""{fieldname: field} the user may read. Child tables take their permissions from the parent."""
	allowed = levels(parent or doctype, "read")
	if parent is None and 0 not in allowed and frappe.has_permission(doctype, "read"):
		allowed.add(0)  # access through sharing
	return {
		df.fieldname: df
		for df in frappe.get_meta(doctype).fields
		if df.permlevel in allowed
		and df.fieldtype not in HIDDEN_FIELDTYPES
		and (df.fieldtype not in no_value_fields or df.fieldtype in table_fields)
		and not df.is_virtual
	}


def writable(doctype: str, parent: str | None = None) -> dict:
	allowed = levels(parent or doctype, "write") | levels(parent or doctype, "create")
	return {
		name: df
		for name, df in readable(doctype, parent).items()
		if df.permlevel in allowed and not df.read_only and not df.hidden
	}


def check_column(doctype: str, fieldname: str) -> str:
	"""Frappe checks field permissions on selected columns only, so every filter and sort passes here too."""
	df = readable(doctype).get(fieldname)
	if fieldname not in STANDARD and fieldname != "docstatus" and (not df or df.fieldtype in table_fields):
		raise ToolError(f"{doctype} has no readable field '{fieldname}'. Call describe_doctype to see its fields.")
	return fieldname
