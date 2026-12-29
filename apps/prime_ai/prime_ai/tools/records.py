import frappe
from frappe import _
from frappe.model import table_fields
from frappe.utils import cint

from prime_ai import policy
from prime_ai.tools.fields import STANDARD, check_column, readable, writable
from prime_ai.tools.registry import ToolError, array, integer, obj, text, tool

MAX_ROWS = 50
LONG_TEXT = 1000
OPERATORS = ["=", "!=", ">", ">=", "<", "<=", "like", "in", "not in", "between", "is set", "is not set"]

FILTERS = array(
	obj(
		field=text("Field name"),
		operator=text("Comparison", enum=OPERATORS),
		values=array(
			{"type": "string"},
			"One value; two for between; several for in. Empty for is set. Dates as YYYY-MM-DD. % is the wildcard for like.",
		),
	),
	"All must match. Empty list for no filter.",
)


def to_filters(doctype: str, filters: list[dict]) -> list:
	result = []
	for f in filters:
		field, operator, values = check_column(doctype, f["field"]), f["operator"], f["values"]
		if operator in ("is set", "is not set"):
			result.append([doctype, field, "is", operator.removeprefix("is ")])
			continue
		if not values or (operator == "between" and len(values) != 2):
			raise ToolError(f"Filter on '{field}' has the wrong number of values")
		value = values if operator in ("in", "not in", "between") else values[0]
		result.append([doctype, field, operator, value])
	return result


def clean(value):
	if isinstance(value, str) and len(value) > LONG_TEXT:
		return value[:LONG_TEXT] + "... [cut]"
	return value


@tool(
	"List the record types you can use, with what you may do with each one.",
	label="Checking available record types",
)
def find_doctype():
	can = {a: set(policy.allowed_doctypes(a)) for a in ("read", "create", "update")}
	permission = {"read": "read", "create": "create", "update": "write"}
	types = []
	for doctype in policy.allowed_doctypes("read"):
		actions = [a for a in can if doctype in can[a] and frappe.has_permission(doctype, permission[a])]
		if actions:
			types.append({"doctype": doctype, "label": _(doctype), "can": actions})
	return {"record_types": types}


@tool(
	"Show the fields of a record type: names, types, options, which are required and which you may set. "
	"Call this before filtering on or setting fields you have not seen.",
	label="Reading the form layout",
	doctype=text("Record type, exactly as returned by find_doctype"),
)
def describe_doctype(doctype):
	policy.check_doctype(doctype)
	return {"doctype": doctype, "url": f"/app/{frappe.scrub(doctype).replace('_', '-')}", "fields": describe(doctype)}


def describe(doctype, parent=None):
	settable = writable(doctype, parent)
	fields = []
	for name, df in readable(doctype, parent).items():
		row = {"field": name, "label": _(df.label or name), "type": df.fieldtype}
		if df.fieldtype in table_fields:
			row["columns"] = describe(df.options, parent or doctype)
		elif df.options and df.fieldtype in ("Link", "Select", "Dynamic Link"):
			row["options"] = df.options.split("\n") if df.fieldtype == "Select" else df.options
		if name in settable:
			row["can_set"] = True
		if df.reqd:
			row["required"] = True
		fields.append(row)
	return fields


@tool(
	"Find records. Returns up to 50 rows and the total number that match.",
	label="Searching records",
	doctype=text("Record type"),
	filters=FILTERS,
	fields=array({"type": "string"}, "Fields to return. The ID is always included."),
	order_by=text("Field to sort by, or null for most recently updated", optional=True),
	descending={"type": "boolean", "description": "Sort from high to low"},
	limit=integer("Rows to return, 1 to 50. Null for 20."),
)
def search_records(doctype, filters, fields, order_by, descending, limit):
	policy.check_doctype(doctype)
	where = to_filters(doctype, filters)
	columns = list(dict.fromkeys(["name", *(check_column(doctype, f) for f in fields)]))
	order = f"`tab{doctype}`.`{check_column(doctype, order_by or 'modified')}`"
	rows = frappe.get_list(
		doctype,
		filters=where,
		fields=columns,
		order_by=f"{order} {'desc' if descending or not order_by else 'asc'}",
		limit_page_length=min(max(cint(limit) or 20, 1), MAX_ROWS),
	)
	return {
		"doctype": doctype,
		"total": count(doctype, where),
		"rows": [{k: clean(v) for k, v in row.items()} for row in rows],
	}


def count(doctype, where):
	return frappe.get_list(doctype, filters=where, fields=["count(*) as total"], order_by="")[0].total


@tool(
	"Read one record in full, including its item rows.",
	label="Opening a record",
	doctype=text("Record type"),
	name=text("The record ID, not its title"),
)
def get_record(doctype, name):
	policy.check_doctype(doctype)
	return {"doctype": doctype, "record": load(doctype, name)}


def load(doctype, name) -> dict:
	missing = _("{0} {1} was not found, or you do not have permission to see it.").format(_(doctype), name)
	if not frappe.db.exists(doctype, name):
		raise ToolError(missing)
	doc = frappe.get_doc(doctype, name)
	if not doc.has_permission("read"):
		raise ToolError(missing)  # same words, so the AI cannot reveal that a hidden record exists
	return visible_values(doc)


def visible_values(doc) -> dict:
	record = {key: doc.get(key) for key in STANDARD if doc.get(key)}
	if doc.meta.is_submittable:
		record["state"] = {0: "Draft", 1: "Submitted", 2: "Cancelled"}[cint(doc.docstatus)]
	for field, df in readable(doc.doctype).items():
		value = doc.get(field)
		if value in (None, "", []):
			continue
		if df.fieldtype in table_fields:
			columns = readable(df.options, doc.doctype)
			value = [
				{c: clean(row.get(c)) for c in columns if row.get(c) not in (None, "", 0)} for row in value
			]
		record[field] = clean(value)
	return record


@tool(
	"Count, total or average records, optionally grouped. Use this for 'how many' and 'how much' questions "
	"instead of adding up search results.",
	label="Calculating totals",
	doctype=text("Record type"),
	filters=FILTERS,
	measure=text("What to calculate", enum=["count", "sum", "avg", "min", "max"]),
	field=text("Number or date field to calculate on. Null for count.", optional=True),
	group_by=text("Field to group by, or null for one overall figure", optional=True),
)
def summarize_records(doctype, filters, measure, field, group_by):
	policy.check_doctype(doctype)
	where = to_filters(doctype, filters)
	if measure == "count":
		value = "count(*)"
	else:
		if not field:
			raise ToolError(f"'{measure}' needs a field")
		value = f"{measure}(`tab{doctype}`.`{check_column(doctype, field)}`)"
	args = {"filters": where, "fields": [f"{value} as value"], "order_by": ""}
	if group_by:
		column = f"`tab{doctype}`.`{check_column(doctype, group_by)}`"
		args |= {
			"fields": [f"{column} as label", f"{value} as value"],
			"group_by": column,
			"order_by": "value desc",
			"limit_page_length": MAX_ROWS,
		}
	rows = frappe.get_list(doctype, **args)
	return {"doctype": doctype, "measure": measure, "field": field, "group_by": group_by, "rows": rows}
