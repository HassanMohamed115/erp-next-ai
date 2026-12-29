import frappe

from prime_ai import policy


def add(bootinfo):
	"""Tell the browser whether to show the assistant. The server checks again on every request."""
	try:
		bootinfo.prime_ai = {"available": policy.user_can_use()}
	except Exception:
		# A problem here must never stop people from opening Desk.
		frappe.log_error(title="AI assistant could not start")
		bootinfo.prime_ai = {"available": False}
