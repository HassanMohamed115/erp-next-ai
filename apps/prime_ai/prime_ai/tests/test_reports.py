from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import frappe
import openpyxl

from prime_ai import api
from prime_ai.install import DEFAULT_REPORTS
from prime_ai.tests.helpers import enable, make_company, make_invoice, make_user
from prime_ai.tests.scripted import call, say
from prime_ai.tests.test_loop import SALES, ChatTestCase
from prime_ai.tools import registry, reports

ACCOUNTS = "ai-accounts@example.com"


def args(report, filters=None, columns=None, sort_by=None):
	return {
		"report": report,
		"filters": [{"field": k, "values": v if isinstance(v, list) else [v]} for k, v in (filters or {}).items()],
		"columns": columns or [],
		"sort_by": sort_by,
	}


class TestReports(ChatTestCase):
	@classmethod
	def setUpClass(cls):
		super().setUpClass()
		make_user(ACCOUNTS, "Accounts User", "Accounts Manager", "Sales User", "Stock User", "Stock Manager")
		frappe.db.delete("User Permission", {"user": ACCOUNTS})  # left over from an interrupted run
		cls.company = make_company()
		cls.small = make_invoice("AI Small Customer", 100)
		cls.big = make_invoice("AI Big Customer", 900)

	def setUp(self):
		enable(allowed_reports=[{"report": r, "max_rows": 50, "filters": f} for r, f in DEFAULT_REPORTS.items()])
		super().setUp()
		frappe.set_user(ACCOUNTS)

	def run_tool(self, tool, *a, **kw):
		return registry.run(tool, args(*a, **kw))

	def test_every_default_report_runs(self):
		listed = {r["report"] for r in registry.run("list_reports", {})["reports"]}
		self.assertEqual(listed, set(DEFAULT_REPORTS))
		for report in DEFAULT_REPORTS:
			with self.subTest(report):
				self.assertNotIn("error", self.run_tool("run_report", report, {"company": self.company}))

	def test_rows_total_and_order(self):
		result = self.run_tool("run_report", "Sales Register", {"company": self.company}, sort_by="grand_total")
		ours = [r["grand_total"] for r in result["rows"]]
		self.assertEqual(ours, sorted(ours, reverse=True))
		self.assertEqual(result["total"]["grand_total"], sum(ours))
		table = result["_display"]["table"]
		self.assertEqual(len(table["rows"]), result["row_count"] + 1)
		one = self.run_tool("run_report", "Sales Register", {"company": self.company, "customer": "AI Big Customer"}, ["customer", "grand_total"])
		self.assertEqual({r["customer"] for r in one["rows"]}, {"AI Big Customer"})
		self.assertEqual(set(one["rows"][0]), {"customer", "grand_total"})
		party = self.run_tool("run_report", "Accounts Receivable", {"company": self.company, "party": ["AI Big Customer"]})
		self.assertEqual({r["party"] for r in party["rows"]}, {"AI Big Customer"})

	def test_the_ai_gets_fewer_rows_than_the_user(self):
		enable(allowed_reports=[{"report": "Sales Register", "max_rows": 1, "filters": DEFAULT_REPORTS["Sales Register"]}])
		frappe.set_user(ACCOUNTS)
		result = self.run_tool("run_report", "Sales Register", {"company": self.company})
		self.assertEqual(len(result["rows"]), 1)
		self.assertGreater(len(result["_display"]["table"]["rows"]), 2)

	def test_bad_input_is_explained(self):
		for report, filters, columns in (
			("General Ledger", {}, []),
			("Sales Register", {"nope": "1"}, []),
			("Sales Register", {"from_date": "soon"}, []),
			("Sales Register", {"customer": "Nobody"}, []),
			("Sales Register", {}, ["nope"]),
			("Accounts Receivable", {"ageing_based_on": "Moon"}, []),
		):
			with self.subTest(filters or columns or report):
				error = self.run_tool("run_report", report, filters, columns)["error"]
				self.assertNotIn("unexpectedly", error)

	def test_permissions(self):
		frappe.set_user("Administrator")
		make_user("ai-employee@example.com", "Employee")
		frappe.set_user("ai-employee@example.com")
		self.assertEqual(registry.run("list_reports", {})["reports"], [])
		for tool in ("run_report", "export_report"):
			self.assertIn("not available", self.run_tool(tool, "Sales Register")["error"])

	def test_customer_restriction_applies(self):
		rule = frappe.get_doc(
			{"doctype": "User Permission", "user": ACCOUNTS, "allow": "Customer", "for_value": "AI Small Customer"}
		).insert(ignore_permissions=True)
		self.addCleanup(rule.delete, ignore_permissions=True)
		result = self.run_tool("run_report", "Sales Register", {"company": self.company})
		self.assertEqual({r["customer"] for r in result["rows"]}, {"AI Small Customer"})
		self.assertNotIn("Big", frappe.as_json(result))

	def test_export(self):
		enable(allowed_roles=[{"role": "Accounts User"}, {"role": "Sales User"}])
		frappe.set_user(ACCOUNTS)
		ask = args("Sales Register", {"company": self.company}, ["customer", "grand_total"])
		with patch.object(frappe.permissions, "can_export", return_value=True):
			name, model = self.ask("Excel please", call("export_report", ask), say("Ready"))
		self.assertNotIn("/files/", model.seen[1][-1].content)
		shown = [m["display"]["file"] for m in api.get_conversation(name)["messages"] if (m["display"] or {}).get("file")]
		self.assertTrue(shown[0]["url"].startswith("/private/files/"))
		file = frappe.get_doc("File", {"file_url": shown[0]["url"]})
		sheet = openpyxl.load_workbook(BytesIO(Path(file.get_full_path()).read_bytes())).active
		self.assertIn("AI Big Customer", [c.value for c in sheet["A"]])
		self.assertTrue(file.has_permission("read"))
		frappe.set_user(SALES)
		self.assertFalse(frappe.get_doc("File", file.name).has_permission("read"))
		frappe.set_user(ACCOUNTS)
		api.delete_conversation(name)
		self.assertFalse(frappe.db.exists("File", file.name))

	def test_export_needs_permission(self):
		# accounting roles may read this report here, but not export it
		self.assertNotIn("error", self.run_tool("run_report", "Sales Register"))
		self.assertIn("permission to export", self.run_tool("export_report", "Sales Register")["error"])

	def test_excel_formulas_are_disarmed(self):
		self.assertEqual(reports.cell("=HYPERLINK(1)"), "'=HYPERLINK(1)")
		self.assertEqual(reports.cell(-5), -5)
