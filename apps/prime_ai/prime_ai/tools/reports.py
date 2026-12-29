"""Approved reports. Frappe checks the report role and record permissions, then we limit what the AI receives."""

import datetime

import frappe
from frappe import _
from frappe.desk import query_report
from frappe.utils import add_months, cint, getdate, strip_html, today

from prime_ai import policy
from prime_ai.tools.registry import ToolError, array, obj, text, tool

DISPLAY_ROWS = 500
EXPORT_ROWS = 50_000
NUMBERS = ("Currency", "Float", "Int", "Percent")

ARGUMENTS = {
	"report": text("Report name, exactly as returned by list_reports"),
	"filters": array(
		obj(
			field=text("Filter name from list_reports"),
			values=array({"type": "string"}, "One value, or several for a List filter. Dates as YYYY-MM-DD. 1 or 0 for Check."),
		),
		"Filters to set. The others keep their default.",
	),
	"columns": array({"type": "string"}, "Column field names to keep. Empty for all columns."),
	"sort_by": text("Column to sort by, largest first", optional=True),
}


def parse_filters(definition: str | None) -> dict[str, dict]:
	"""Read the filter list from AI Settings. One per line: `name: Type options, required = default`."""
	result = {}
	for line in (definition or "").splitlines():
		name, colon, rest = line.partition(":")
		if not colon:
			continue
		rest, _equals, default = rest.partition("=")
		rest, required, _after = rest.partition(", required")
		kind, _space, options = rest.strip().partition(" ")
		result[name.strip()] = {
			"type": kind,
			"options": options.strip(),
			"required": bool(required),
			"default": default.strip() or None,
		}
	return result


def default_value(spec: dict):
	value = spec["default"]
	if value == "today":
		return today()
	if value == "month ago":
		return add_months(today(), -1)
	if value == "own company":
		return frappe.defaults.get_user_default("Company") or frappe.db.get_single_value(
			"Global Defaults", "default_company"
		)
	return value


def to_filters(specs: dict, given: list[dict]) -> dict:
	filters = {name: value for name, spec in specs.items() if (value := default_value(spec)) is not None}
	for row in given:
		name, values = row["field"], row["values"]
		if name not in specs:
			raise ToolError(f"Unknown filter '{name}'. Available: {', '.join(specs) or 'none'}")
		if values:
			filters[name] = convert(name, specs[name], values)
	missing = [name for name, spec in specs.items() if spec["required"] and not filters.get(name)]
	if missing:
		raise ToolError(f"These filters are required: {', '.join(missing)}")
	return filters


def convert(name: str, spec: dict, values: list[str]):
	kind, options = spec["type"], spec["options"]
	if kind != "List" and len(values) != 1:
		raise ToolError(f"Filter '{name}' takes one value")
	if kind == "Date":
		try:
			return str(getdate(values[0]))
		except Exception as e:
			raise ToolError(f"Filter '{name}' must be a date as YYYY-MM-DD") from e
	if kind == "Check":
		return cint(values[0])
	if kind == "Select" and values[0] not in options.split(" | "):
		raise ToolError(f"Filter '{name}' must be one of: {options}")
	if kind in ("Link", "List") and frappe.db.exists("DocType", options):
		for value in values:
			# An unreadable record gets the same answer as a missing one.
			if not frappe.db.exists(options, value) or not frappe.has_permission(options, "read", value):
				raise ToolError(f"{options} '{value}' was not found. Search for the exact ID first.")
	return values if kind == "List" else values[0]


def usable_reports() -> dict[str, frappe._dict]:
	result = {}
	for row in policy.settings().allowed_reports:
		report = frappe.db.get_value("Report", row.report, ["name", "ref_doctype", "disabled"], as_dict=True)
		if not report or report.disabled or not frappe.has_permission(report.ref_doctype, "report"):
			continue
		if frappe.get_cached_doc("Report", report.name).is_permitted():
			result[report.name] = frappe._dict(row.as_dict(), ref_doctype=report.ref_doctype)
	return result


@tool("List the reports you can run, with their filters.", label="Checking available reports")
def list_reports():
	return {
		"reports": [
			{"report": name, "label": _(name), "filters": (row.filters or "").splitlines()}
			for name, row in usable_reports().items()
		]
	}


def fetch(report: str, filters: list[dict], columns: list[str], sort_by: str | None) -> frappe._dict:
	row = usable_reports().get(report)
	if not row:
		raise ToolError(f"Report '{report}' is not available to this user. Use list_reports.")
	values = to_filters(parse_filters(row.filters), filters)
	data = frappe._dict(
		query_report.run(report, dict(values), ignore_prepared_report=True, are_default_filters=False)
	)
	all_columns = [frappe._dict(c) for c in data.columns or [] if c.get("fieldname") and not c.get("hidden")]
	names = [c.fieldname for c in all_columns]
	if unknown := set([*columns, *([sort_by] if sort_by else [])]) - set(names):
		raise ToolError(f"Unknown columns: {', '.join(sorted(unknown))}. Available: {', '.join(names)}")

	rows, total = [], None
	result = list(data.result or [])
	if data.add_total_row and result and isinstance(result[-1], list):
		total = dict(zip([c.get("fieldname") for c in data.columns], result.pop(), strict=False))
	for r in result:
		r = r if isinstance(r, dict) else dict(zip(names, r, strict=False))
		if any(v not in (None, "") for v in r.values()):
			rows.append(r)
	if sort_by:
		number = next(c for c in all_columns if c.fieldname == sort_by).fieldtype in NUMBERS
		rows.sort(
			key=lambda r: (frappe.utils.flt(r.get(sort_by)) if number else str(r.get(sort_by) or "")), reverse=True
		)
	if columns:
		shown = [c for name in columns for c in all_columns if c.fieldname == name]
	else:
		shown = [c for c in all_columns if any(r.get(c.fieldname) for r in rows)] or all_columns
	return frappe._dict(
		report=report, filters=values, columns=shown, rows=rows, total=total, max_rows=row.max_rows or 50,
		ref_doctype=row.ref_doctype, chart=data.chart,
	)  # fmt: skip


def compact(row: dict, columns: list) -> dict:
	return {c.fieldname: row[c.fieldname] for c in columns if row.get(c.fieldname) not in (None, "")}


def shown_text(value, column, row) -> str:
	if value in (None, ""):
		return ""
	if column.fieldtype in ("Currency", "Float", "Int", "Percent", "Date", "Datetime"):
		return strip_html(str(frappe.format_value(value, column, frappe._dict(row))))
	return strip_html(str(value))


def chart_data(chart) -> dict | None:
	data = (chart or {}).get("data") or {}
	labels, sets = data.get("labels") or [], data.get("datasets") or []
	if not (1 < len(labels) <= 60) or not sets:
		return None
	kind = chart.get("type") if chart.get("type") in ("bar", "line", "pie", "percentage", "donut") else "bar"
	return {
		"type": kind,
		"labels": [strip_html(str(label)) for label in labels],
		"datasets": [{"name": str(s.get("name") or ""), "values": s.get("values") or []} for s in sets],
	}


@tool(
	"Run a report. The user sees the result as a table and chart in the chat, so do not repeat the rows; "
	"give the conclusion. You receive the first rows and the total.",
	label="Running a report",
	**ARGUMENTS,
)
def run_report(report, filters, columns, sort_by):
	data = fetch(report, filters, columns, sort_by)
	rows = [compact(r, data.columns) for r in data.rows[: data.max_rows]]
	shown = data.rows[:DISPLAY_ROWS] + ([data.total] if data.total else [])
	return {
		"report": report,
		"filters": data.filters,
		"columns": {c.fieldname: _(c.label) for c in data.columns},
		"row_count": len(data.rows),
		"rows_included": len(rows),
		"rows": rows,
		"total": compact(data.total, data.columns) if data.total else None,
		"_display": {
			"table": {
				"title": _(report),
				"report": report,
				"filters": data.filters,
				"total": len(data.rows),
				"columns": [{"label": _(c.label), "number": c.fieldtype in NUMBERS} for c in data.columns],
				"rows": [[shown_text(r.get(c.fieldname), c, r) for c in data.columns] for r in shown],
				"chart": chart_data(data.chart),
			}
		},
	}


@tool(
	"Create an Excel file of a report. The user gets a download button in the chat. Use only when a file is asked for.",
	label="Preparing an Excel file",
	**ARGUMENTS,
)
def export_report(report, filters, columns, sort_by):
	from frappe.utils.xlsxutils import make_xlsx

	row = usable_reports().get(report)
	if row and not frappe.permissions.can_export(row.ref_doctype):
		raise ToolError(_("You do not have permission to export {0} data.").format(_(row.ref_doctype)))
	data = fetch(report, filters, columns, sort_by)
	if len(data.rows) > EXPORT_ROWS:
		raise ToolError(f"The report has {len(data.rows)} rows; the limit is {EXPORT_ROWS}. Narrow the filters.")
	rows = data.rows + ([data.total] if data.total else [])
	sheet = [[_(c.label) for c in data.columns]]
	sheet += [[cell(r.get(c.fieldname)) for c in data.columns] for r in rows]
	name = f"{report} {frappe.utils.now_datetime():%Y-%m-%d %H%M}.xlsx"
	file = frappe.get_doc(
		{
			"doctype": "File",
			"file_name": name,
			"content": make_xlsx(sheet, report[:31]).getvalue(),
			"is_private": 1,
			# deleted together with the chat
			"attached_to_doctype": "AI Conversation",
			"attached_to_name": frappe.flags.prime_ai_conversation,
		}
	).insert(ignore_permissions=True)
	return {
		"created": name,
		"row_count": len(data.rows),
		"_display": {"file": {"name": name, "url": file.file_url, "rows": len(data.rows)}},
	}


def cell(value):
	if isinstance(value, str) and value.startswith(("=", "+", "-", "@")):
		return "'" + value  # Excel must not run text from a record as a formula
	return value if isinstance(value, (str, int, float, datetime.date, datetime.datetime)) else (value and str(value))
