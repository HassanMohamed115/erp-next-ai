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

	settings.save(ignore_permissions=True)
