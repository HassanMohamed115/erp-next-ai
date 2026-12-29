import frappe

PASSWORD_FREE = {"send_welcome_email": 0, "enabled": 1}


def make_user(email: str, *roles: str) -> str:
	if not frappe.db.exists("User", email):
		frappe.get_doc(
			{"doctype": "User", "email": email, "first_name": email.split("@")[0], **PASSWORD_FREE}
		).insert(ignore_permissions=True)
	user = frappe.get_doc("User", email)
	user.language = "en"
	user.set("roles", [])
	user.add_roles(*roles)
	return email


def enable(**values):
	"""Turn the assistant on for every test role."""
	settings = frappe.get_single("AI Settings")
	settings.enabled = 1
	settings.set("allowed_roles", [{"role": r} for r in ("System Manager", "Sales User", "Employee")])
	settings.update(values)
	settings.save(ignore_permissions=True)


def allow(doctype: str, read=1, create=0, update=0):
	settings = frappe.get_single("AI Settings")
	rows = [r for r in settings.allowed_doctypes if r.document_type != doctype]
	settings.set("allowed_doctypes", rows)
	settings.append(
		"allowed_doctypes",
		{"document_type": doctype, "allow_read": read, "allow_create": create, "allow_update": update},
	)
	settings.save(ignore_permissions=True)


def make_lead(name: str, **values):
	return frappe.get_doc({"doctype": "Lead", "first_name": name, **values}).insert(ignore_permissions=True)


def make_company() -> str:
	name = "AI Test Company"
	if not frappe.db.exists("Company", name):
		if not frappe.db.exists("Warehouse Type", "Transit"):
			frappe.get_doc({"doctype": "Warehouse Type", "name": "Transit"}).insert()
		frappe.get_doc(
			{
				"doctype": "Company",
				"company_name": name,
				"abbr": "AITC",
				"default_currency": "EGP",
				"country": "Egypt",
			}
		).insert(ignore_permissions=True)
	return name


def make_employee(user: str | None = None, first_name: str = "Worker"):
	existing = user and frappe.db.get_value("Employee", {"user_id": user})
	if existing:
		return frappe.get_doc("Employee", existing)
	if not frappe.db.exists("Gender", "Male"):
		frappe.get_doc({"doctype": "Gender", "gender": "Male"}).insert(ignore_permissions=True)
	return frappe.get_doc(
		{
			"doctype": "Employee",
			"first_name": first_name,
			"company": make_company(),
			"gender": "Male",
			"date_of_birth": "1990-01-01",
			"date_of_joining": "2020-01-01",
			"status": "Active",
			"user_id": user,
			"create_user_permission": 1 if user else 0,
		}
	).insert(ignore_permissions=True)


def make_invoice(customer: str, amount: float):
	"""A submitted sales invoice, with everything it needs."""
	company = make_company()
	ensure("Fiscal Year", "AI Test Year", year="AI Test Year", year_start_date=frappe.utils.nowdate()[:4] + "-01-01", year_end_date=frappe.utils.nowdate()[:4] + "-12-31")
	ensure("Party Type", "Customer", party_type="Customer", account_type="Receivable")
	ensure("Customer Group", "AI Group", customer_group_name="AI Group")
	ensure("Territory", "AI Territory", territory_name="AI Territory")
	ensure("Item Group", "AI Items", item_group_name="AI Items")
	ensure("UOM", "Nos", uom_name="Nos")
	ensure("Price List", "AI Selling", price_list_name="AI Selling", selling=1, enabled=1, currency="EGP")
	ensure("Customer", customer, customer_name=customer, customer_group="AI Group", territory="AI Territory")
	ensure("Item", "AI Service", item_code="AI Service", item_name="AI Service", item_group="AI Items", stock_uom="Nos", is_stock_item=0)
	doc = frappe.get_doc(
		{
			"doctype": "Sales Invoice",
			"customer": customer,
			"company": company,
			"currency": "EGP",
			"selling_price_list": "AI Selling",
			"items": [{"item_code": "AI Service", "qty": 1, "rate": amount}],
		}
	)
	doc.insert(ignore_permissions=True, ignore_mandatory=True)
	doc.submit()
	return doc


def ensure(doctype: str, name: str, **values):
	if not frappe.db.exists(doctype, name):
		frappe.get_doc({"doctype": doctype, **values}).insert(ignore_permissions=True, ignore_mandatory=True)
	return name
