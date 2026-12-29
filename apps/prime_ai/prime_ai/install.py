import frappe

# Types missing on a site are skipped.
DEFAULT_DOCTYPES = [
	"Lead",
	"Customer",
	"Quotation",
	"Leave Application",
	"Expense Claim",
	# other business records
	"Opportunity",
	"Sales Order",
	"Sales Invoice",
	"Delivery Note",
	"Purchase Order",
	"Purchase Invoice",
	"Payment Entry",
	"Supplier",
	"Item",
	"Item Price",
	"Contact",
	"Address",
	"Employee",
	"Project",
	"Task",
	# lists that the records above refer to
	"Company",
	"Customer Group",
	"Territory",
	"Item Group",
	"Lead Source",
	"Campaign",
	"UOM",
	"Warehouse",
	"Price List",
	"Cost Center",
	"Leave Type",
	"Expense Claim Type",
	"Product",
	"Status",
	"Unit",
]

# The filters of a report live in its browser code, so the ones the AI may set are listed here.
DEFAULT_REPORTS = {
	"Sales Register": """from_date: Date, required = month ago
to_date: Date, required = today
company: Link Company = own company
customer: Link Customer
customer_group: Link Customer Group
item_group: Link Item Group
warehouse: Link Warehouse
cost_center: Link Cost Center""",
	"Accounts Receivable": """company: Link Company, required = own company
report_date: Date, required = today
party_type: Select Customer = Customer
party: List Customer
customer_group: List Customer Group
territory: Link Territory
sales_person: Link Sales Person
ageing_based_on: Select Posting Date | Due Date = Due Date
range: Data = 30, 60, 90, 120
group_by_party: Check""",
	"Sales Order Analysis": """company: Link Company, required = own company
from_date: Date, required = month ago
to_date: Date, required = today
sales_order: List Sales Order
warehouse: Link Warehouse
status: List To Pay | To Bill | To Deliver | To Deliver and Bill | Completed | Closed
group_by_so: Check""",
	"Stock Balance": """company: Link Company, required = own company
from_date: Date, required = month ago
to_date: Date, required = today
item_group: Link Item Group
item_code: Link Item
warehouse: Link Warehouse
valuation_field_type: Select Currency | Float = Currency
include_zero_stock_items: Check""",
}


def after_install():
	settings = frappe.get_single("AI Settings")
	if settings.allowed_roles:
		return

	# On from the start, for System Managers only. Other roles are added in AI Settings.
	settings.enabled = 1
	settings.append("allowed_roles", {"role": "System Manager"})
	for doctype in DEFAULT_DOCTYPES:
		if frappe.db.exists("DocType", doctype):
			settings.append("allowed_doctypes", {"document_type": doctype, "allow_read": 1})

	for report, filters in DEFAULT_REPORTS.items():
		if frappe.db.exists("Report", report):
			settings.append("allowed_reports", {"report": report, "max_rows": 50, "filters": filters})
	settings.save(ignore_permissions=True)
