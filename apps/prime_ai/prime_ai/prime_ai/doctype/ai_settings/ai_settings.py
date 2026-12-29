import frappe
from frappe import _
from frappe.model.document import Document

from prime_ai import policy


class AISettings(Document):
	def validate(self):
		for row in self.allowed_doctypes:
			if policy.is_blocked(row.document_type):
				frappe.throw(
					_("Row {0}: {1} is protected and can never be used by the assistant.").format(
						row.idx, frappe.bold(row.document_type)
					)
				)
