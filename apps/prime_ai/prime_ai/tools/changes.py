"""Proposals to create or update a record. Nothing in the two tools can save: they return a description,
which the user sees as a card. Only actions.approve calls save()."""

import frappe
from frappe import _
from frappe.model import table_fields
from frappe.utils import cint, flt, get_datetime, getdate, strip_html

from prime_ai import policy, rules
from prime_ai.tools.fields import readable, writable
from prime_ai.tools.records import load
from prime_ai.tools.registry import ToolError, array, integer, obj, text, tool

MAX_ITEMS = 100
NUMBERS = ("Currency", "Float", "Percent", "Int")
FORMATTED = (*NUMBERS, "Date", "Datetime", "Time", "Duration")
TOTALS = ("net_total", "total_taxes_and_charges", "grand_total", "total_claimed_amount", "total_leave_days")

VALUES = array(
	obj(
		field=text("Field name from describe_doctype, one with can_set"),
		value=text("The value as text. Dates as YYYY-MM-DD, numbers without separators, 1 or 0 for Check. Null clears it.", optional=True),
	),
	"Field values. Not for table fields.",
)
TABLES = array(
	obj(
		field=text("Table field name, for example items"),
		rows=array(
			obj(row=integer("Number of an existing row to change, or null to add a new row"), values=VALUES), "Rows"
		),
	),
	"Rows of table fields. Empty list if there are none.",
)


@tool(
	"Propose a new record. The user sees it as a card and decides; it is not saved before they approve.",
	label="Preparing a new record",
	needs_approval=True,
	doctype=text("Record type"),
	values=VALUES,
	tables=TABLES,
)
def propose_create(doctype, values, tables):
	return propose({"action": "Create", "doctype": doctype, "name": None, "values": values, "tables": tables})


@tool(
	"Propose changes to an existing record. The user sees old and new values and decides; nothing is saved before "
	"they approve. Submitted records cannot be changed.",
	label="Preparing a change",
	needs_approval=True,
	doctype=text("Record type"),
	name=text("The record ID"),
	values=VALUES,
	tables=TABLES,
)
def propose_update(doctype, name, values, tables):
	return propose({"action": "Update", "doctype": doctype, "name": name, "values": values, "tables": tables})


def propose(change: dict) -> dict:
	frappe.db.savepoint("prime_ai_preview")
	try:
		doc, before = build(change)
		check(doc)
		preview = describe(doc, before, change)
		return {"_proposal": {**change, "preview": preview, "base_modified": before and str(before.modified)}}
	finally:
		# Form logic runs while building the preview. Whatever it may have written is undone here.
		frappe.db.rollback(save_point="prime_ai_preview")


def build(change: dict, lock: bool = False):
	"""The record with the change applied in memory, and the record as it was."""
	doctype, is_new = change["doctype"], change["action"] == "Create"
	policy.check_doctype(doctype, "create" if is_new else "update")
	if not change["values"] and not change["tables"]:
		raise ToolError("No values were given")

	before = None
	if is_new:
		doc = frappe.new_doc(doctype)
	else:
		load(doctype, change["name"])  # refuses records the user may not see
		doc = frappe.get_doc(doctype, change["name"], for_update=lock)
		if doc.docstatus != 0:
			raise ToolError("Only drafts can be changed; this record is submitted or cancelled")
		before = frappe.get_doc(doctype, change["name"])
		doc._doc_before_save = before
	doc.check_permission("create" if is_new else "write")
	doc._action = "save"  # Frappe sets this when saving, and its link check needs it

	set_values(doc, change["values"])
	for table in change["tables"]:
		set_rows(doc, table)
	return doc, before


def set_values(doc, values, parent=None):
	allowed = writable(doc.doctype, parent)
	for row in values:
		df = allowed.get(row["field"])
		if not df or df.fieldtype in table_fields:
			raise ToolError(f"{doc.doctype} has no field '{row['field']}' that you can set. Call describe_doctype.")
		doc.set(df.fieldname, convert(row["value"], df))


def set_rows(doc, table):
	df = writable(doc.doctype).get(table["field"])
	if not df or df.fieldtype not in table_fields:
		raise ToolError(f"{doc.doctype} has no table '{table['field']}' that you can set")
	if len(table["rows"]) > MAX_ITEMS:
		raise ToolError(f"A proposal can hold up to {MAX_ITEMS} rows")
	existing = {r.idx: r for r in doc.get(df.fieldname) or []}
	for row in table["rows"]:
		if row["row"] is None:
			target = doc.append(df.fieldname, {})
		elif not (target := existing.get(row["row"])):
			raise ToolError(f"Table '{df.fieldname}' has no row {row['row']}")
		set_values(target, row["values"], doc.doctype)


def convert(value, df):
	if value is None or value == "":
		return None
	wrong = ToolError(f"'{value}' is not a valid {df.fieldtype} for {df.fieldname}")
	if df.fieldtype in ("Check", "Int"):
		if not value.strip().lstrip("-").isdigit():
			raise wrong
		return cint(value)
	if df.fieldtype in NUMBERS:
		try:
			float(value)
		except ValueError:
			raise wrong from None
		return flt(value)
	if df.fieldtype in ("Date", "Datetime"):
		try:
			return str(getdate(value) if df.fieldtype == "Date" else get_datetime(value))
		except Exception:
			raise wrong from None
	if df.fieldtype == "Select" and value not in (df.options or "").split("\n"):
		raise ToolError(f"{df.fieldname} must be one of: {', '.join(o for o in df.options.split(chr(10)) if o)}")
	return value


def fill_in(doc):
	"""Prices, currency and similar values that the form would fetch. Lead has the method too, but no items."""
	if doc.is_new() and doc.meta.has_field("items") and hasattr(doc, "set_missing_values"):
		doc.run_method("set_missing_values")


def check(doc):
	"""Find problems before the user is asked. Saving checks everything again."""
	rules.check(doc)
	doc.check_permission("create" if doc.is_new() else "write")  # again, now that linked records are known
	doc._validate_links()
	fill_in(doc)
	if doc.meta.has_field("items") and hasattr(doc, "calculate_taxes_and_totals"):
		doc.calculate_taxes_and_totals()

	missing = []
	for d in [doc, *doc.get_all_children()]:
		can_set = writable(d.doctype, doc.doctype if d is not doc else None)
		for field, _message in d._get_missing_mandatory_fields():
			if field in can_set:
				missing.append(field if d is doc else f"{d.parentfield} row {d.idx}: {field}")
	if missing:
		raise ToolError(f"These required fields have no value: {', '.join(missing)}")


def currency_of(df, row, doc) -> str | None:
	"""Frappe looks up an item row's currency through its saved parent, which does not exist yet in a preview."""
	options = df.options or ""
	if options.count(":") == 2:  # for example Company:company:default_currency
		doctype, link, field = options.split(":")
		name = row.get(link) or doc.get(link)
		return name and frappe.get_cached_value(doctype, name, field)
	return (options and (row.get(options) or doc.get(options))) or None


def shown(row, field, df, doc=None) -> str:
	"""A value as the user reads it on the form. For an item row, pass its document too."""
	doc = doc or row
	value = row.get(field)
	if value in (None, ""):
		return ""
	if df.fieldtype == "Check":
		return _("Yes") if cint(value) else _("No")
	if df.fieldtype in FORMATTED:
		currency = currency_of(df, row, doc) if df.fieldtype == "Currency" else None
		return strip_html(str(frappe.format_value(value, df, row, currency=currency)))
	if df.fieldtype == "Link":
		title_field = frappe.get_meta(df.options).title_field
		if title_field and frappe.has_permission(df.options, "read", value):
			title = frappe.db.get_value(df.options, value, title_field)
			if title and title != value:
				return f"{value} ({title})"
	return str(value)


def describe(doc, before, change) -> dict:
	"""The card. Everything that was proposed is on it, plus what the system filled in."""
	fields, given = readable(doc.doctype), [row["field"] for row in change["values"]]
	names = list(given)
	if before:
		names += [f for f in TOTALS if f in fields and shown(doc, f, fields[f]) != shown(before, f, fields[f])]
	else:
		names += [
			f for f, df in fields.items()
			if (df.reqd or f in TOTALS) and df.fieldtype not in table_fields and doc.get(f) and not df.hidden
		]  # fmt: skip
	rows = []
	for name in dict.fromkeys(names):
		df = fields[name]
		rows.append(
			{
				"field": name,
				"label": _(df.label or name) + ("" if name in given else " *"),
				"old": shown(before, name, df) if before else "",
				"new": shown(doc, name, df),
			}
		)
	notes = rules.notes(doc, is_new=not before)
	if any(row["label"].endswith(" *") for row in rows):
		notes.append(_("Fields marked * were filled in by the system."))
	return {
		"title": (_("Change {0}") if before else _("New {0}")).format(_(doc.doctype))
		+ (f": {change['name']}" if before else ""),
		"fields": rows,
		"tables": [describe_table(doc, table, bool(before)) for table in change["tables"]],
		"notes": notes,
	}


def describe_table(doc, table, is_update: bool) -> dict:
	df = doc.meta.get_field(table["field"])
	columns = readable(df.options, doc.doctype)
	changed = {v["field"] for row in table["rows"] for v in row["values"]}
	names = [f for f, c in columns.items() if f in changed or (c.in_list_view and any(r.get(f) for r in doc.get(df.fieldname)))]
	return {
		"field": df.fieldname,
		"label": _(df.label) + (f" ({_('after the change')})" if is_update else ""),
		"names": names,
		"columns": [{"label": "#"}, *({"label": _(columns[f].label), "number": columns[f].fieldtype in NUMBERS} for f in names)],
		"rows": [[str(r.idx), *(shown(r, f, columns[f], doc) for f in names)] for r in doc.get(df.fieldname)],
	}


def apply(change: dict, preview: dict, base_modified: str | None):
	"""Save the stored proposal as the current user. Returns the record and where it differs from the card."""
	doc, _before = build(change, lock=True)
	if change["action"] == "Create":
		rules.check(doc)
		fill_in(doc)
		doc.insert()
	else:
		if str(doc.modified) != base_modified:
			raise ToolError(_("Someone changed this record after the proposal was made. Please ask again."))
		rules.check(doc)
		doc._doc_before_save = None
		doc.save()
	doc.reload()

	fields = readable(doc.doctype)
	differences = [
		{"label": row["label"].removesuffix(" *"), "expected": row["new"], "saved": now}
		for row in preview["fields"]
		if row["field"] in fields and (now := shown(doc, row["field"], fields[row["field"]])) != row["new"]
	]
	for table in preview["tables"]:
		current = describe_table(doc, {"field": table["field"], "rows": []}, False)
		columns = readable(doc.meta.get_field(table["field"]).options, doc.doctype)
		saved = [[str(r.idx), *(shown(r, f, columns[f], doc) for f in table["names"])] for r in doc.get(table["field"])]
		if saved != table["rows"]:
			differences.append(
				{
					"label": current["label"],
					"expected": "; ".join(" | ".join(r) for r in table["rows"]),
					"saved": "; ".join(" | ".join(r) for r in saved),
				}
			)
	return doc, differences
