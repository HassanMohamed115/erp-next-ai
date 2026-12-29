import frappe

# (doctype, read, create, update). Types missing on a site are skipped.
DEFAULT_DOCTYPES = [
	("Lead", 1, 1, 1),
	("Customer", 1, 1, 1),
	("Quotation", 1, 1, 1),
	("Leave Application", 1, 1, 1),
	("Expense Claim", 1, 1, 1),
	# read only: business records
	("Opportunity", 1, 0, 0),
	("Sales Order", 1, 0, 0),
	("Sales Invoice", 1, 0, 0),
	("Delivery Note", 1, 0, 0),
	("Purchase Order", 1, 0, 0),
	("Purchase Invoice", 1, 0, 0),
	("Payment Entry", 1, 0, 0),
	("Supplier", 1, 0, 0),
	("Item", 1, 0, 0),
	("Item Price", 1, 0, 0),
	("Contact", 1, 0, 0),
	("Address", 1, 0, 0),
	("Employee", 1, 0, 0),
	("Project", 1, 0, 0),
	("Task", 1, 0, 0),
	# read only: lists the AI needs to fill in the records above
	("Company", 1, 0, 0),
	("Customer Group", 1, 0, 0),
	("Territory", 1, 0, 0),
	("Item Group", 1, 0, 0),
	("Lead Source", 1, 0, 0),
	("Campaign", 1, 0, 0),
	("UOM", 1, 0, 0),
	("Warehouse", 1, 0, 0),
	("Price List", 1, 0, 0),
	("Cost Center", 1, 0, 0),
	("Leave Type", 1, 0, 0),
	("Expense Claim Type", 1, 0, 0),
	("Product", 1, 0, 0),
	("Status", 1, 0, 0),
	("Unit", 1, 0, 0),
]


def after_install():
	settings = frappe.get_single("AI Settings")
	if settings.allowed_roles:
		return

	# On from the start, for System Managers only. Other roles are added in AI Settings.
	settings.enabled = 1
	settings.append("allowed_roles", {"role": "System Manager"})
	for doctype, read, create, update in DEFAULT_DOCTYPES:
		if frappe.db.exists("DocType", doctype):
			settings.append(
				"allowed_doctypes",
				{
					"document_type": doctype,
					"allow_read": read,
					"allow_create": create,
					"allow_update": update,
				},
			)

	settings.save(ignore_permissions=True)
