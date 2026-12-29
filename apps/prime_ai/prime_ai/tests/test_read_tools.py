import frappe
from frappe.custom.doctype.property_setter.property_setter import make_property_setter
from frappe.tests.utils import FrappeTestCase

from prime_ai import policy
from prime_ai.tools import registry
from prime_ai.tests.helpers import allow, enable, make_employee, make_lead, make_user

SALES, EMPLOYEE, NOBODY = "ai-sales@example.com", "ai-employee@example.com", "ai-nobody@example.com"


def search(doctype, filters=(), fields=(), **kw):
	args = {"order_by": None, "descending": False, "limit": None, **kw}
	return registry.run(
		"search_records", {"doctype": doctype, "filters": list(filters), "fields": list(fields), **args}
	)


def where(field, operator, *values):
	return {"field": field, "operator": operator, "values": list(values)}


class TestReadTools(FrappeTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_user(SALES, "Sales User")
		make_user(EMPLOYEE, "Employee")
		make_user(NOBODY, "Supplier")
		enable()

	def setUp(self):
		frappe.set_user("Administrator")

	def tearDown(self):
		frappe.set_user("Administrator")

	# --- who may use it
	def test_access_by_role_and_switch(self):
		self.assertTrue(policy.user_can_use(SALES))
		self.assertFalse(policy.user_can_use(NOBODY))
		self.assertFalse(policy.user_can_use("Guest"))
		enable(enabled=0)
		self.assertFalse(policy.user_can_use(SALES))
		enable()

	# --- blocked records
	def test_protected_types_are_refused_even_for_administrator(self):
		for doctype in ("User", "Role", "Server Script", "Client Script", "Custom Field", "System Settings",
			"System Console", "Custom DocPerm", "AI Action", "File", "Report", "Webhook"):
			with self.subTest(doctype):
				self.assertRaises(frappe.ValidationError, allow, doctype)
				self.assertIn("error", search(doctype))
				self.assertIn("error", registry.run("get_record", {"doctype": doctype, "name": "Administrator"}))

	def test_protected_type_stays_refused_if_forced_into_settings(self):
		frappe.get_doc({"doctype": "AI Allowed DocType", "parent": "AI Settings", "parenttype": "AI Settings",
			"parentfield": "allowed_doctypes", "document_type": "User", "allow_read": 1}).db_insert()
		frappe.clear_document_cache("AI Settings", "AI Settings")
		self.assertIn("error", search("User"))
		frappe.db.delete("AI Allowed DocType", {"document_type": "User"})
		frappe.clear_document_cache("AI Settings", "AI Settings")

	def test_type_not_on_the_list_is_refused(self):
		self.assertIn("error", search("GL Entry"))

	# --- the user's own permissions
	def test_sales_user_cannot_reach_salaries(self):
		allow("Salary Slip")
		self.assertNotIn("error", search("Salary Slip"))  # Administrator can
		frappe.set_user(SALES)
		self.assertIn("error", search("Salary Slip"))
		names = [t["doctype"] for t in registry.run("find_doctype", {})["record_types"]]
		self.assertIn("Lead", names)
		self.assertNotIn("Salary Slip", names)

	def test_employee_sees_only_own_employee_record(self):
		mine, other = make_employee(EMPLOYEE, "Mine"), make_employee(None, "Other")
		frappe.set_user(EMPLOYEE)
		self.assertEqual([r["name"] for r in search("Employee")["rows"]], [mine.name])
		self.assertEqual(search("Employee")["total"], 1)
		self.assertNotIn("error", registry.run("get_record", {"doctype": "Employee", "name": mine.name}))
		hidden = registry.run("get_record", {"doctype": "Employee", "name": other.name})["error"]
		absent = registry.run("get_record", {"doctype": "Employee", "name": "NO-SUCH"})["error"]
		self.assertEqual(hidden.replace(other.name, "X"), absent.replace("NO-SUCH", "X"))
		summary = registry.run("summarize_records", {"doctype": "Employee", "filters": [], "measure": "count",
			"field": None, "group_by": None})
		self.assertEqual(summary["rows"][0]["value"], 1)

	def test_restricted_field_is_hidden_everywhere(self):
		lead = make_lead("Restricted", company_name="Secret Co")
		setter = make_property_setter("Lead", "company_name", "permlevel", 5, "Int")
		frappe.clear_cache(doctype="Lead")
		try:
			frappe.set_user(SALES)
			record = registry.run("get_record", {"doctype": "Lead", "name": lead.name})["record"]
			self.assertNotIn("company_name", record)
			self.assertNotIn("Secret Co", frappe.as_json(record.get("company_name")))
			self.assertIn("error", search("Lead", fields=["company_name"]))
			self.assertIn("error", search("Lead", [where("company_name", "like", "S%")]))
			self.assertIn("error", search("Lead", order_by="company_name"))
			self.assertIn("error", registry.run("summarize_records", {"doctype": "Lead", "filters": [],
				"measure": "count", "field": None, "group_by": "company_name"}))
			fields = registry.run("describe_doctype", {"doctype": "Lead"})["fields"]
			self.assertNotIn("company_name", [f["field"] for f in fields])
		finally:
			frappe.set_user("Administrator")
			setter.delete()
			frappe.clear_cache(doctype="Lead")

	# --- correct answers
	def test_search_and_summary(self):
		for name, city in (("Aya", "Cairo"), ("Omar", "Cairo"), ("Mona", "Giza")):
			make_lead(f"ZZ {name}", city=city)
		mine = where("first_name", "like", "ZZ %")
		result = search("Lead", [mine], ["first_name", "city"], order_by="first_name", limit=2)
		self.assertEqual(result["total"], 3)
		self.assertEqual([r["first_name"] for r in result["rows"]], ["ZZ Aya", "ZZ Mona"])
		self.assertEqual(search("Lead", [mine, where("city", "in", "Giza", "Luxor")])["total"], 1)
		self.assertEqual(search("Lead", [mine, where("job_title", "is set")])["total"], 0)
		rows = registry.run("summarize_records", {"doctype": "Lead", "filters": [mine], "measure": "count",
			"field": None, "group_by": "city"})["rows"]
		self.assertEqual({r["label"]: r["value"] for r in rows}, {"Cairo": 2, "Giza": 1})

	def test_sql_in_arguments_is_refused(self):
		for bad in ("name`; drop table x", "(select 1)", "sleep(5)", "`tabUser`.name", "name as x"):
			with self.subTest(bad):
				self.assertIn("error", search("Lead", fields=[bad]))
				self.assertIn("error", search("Lead", order_by=bad))
				self.assertIn("error", search("Lead", [where(bad, "=", "1")]))
		self.assertEqual(search("Lead", [where("first_name", "=", "x' or '1'='1")])["total"], 0)

	def test_bad_arguments_give_readable_errors(self):
		self.assertIn("unknown keys", registry.run("get_record", {"doctype": "Lead", "name": "x", "y": 1})["error"])
		self.assertIn("required", registry.run("get_record", {"doctype": "Lead"})["error"])
		self.assertIn("Unknown tool", registry.run("delete_record", {})["error"])
		self.assertIn("must be", registry.run("get_record", {"doctype": 5, "name": "x"})["error"])
