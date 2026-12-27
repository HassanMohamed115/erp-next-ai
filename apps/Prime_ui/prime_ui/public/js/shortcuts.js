// Ctrl+G with an empty search box lists these shortcuts first. Typing searches as before.
(() => {
	const PAGE = ["Workspaces", "ADVIXS Manager"];
	const DOCTYPES = [
		"Journal Entry",
		"Payment Entry",
		"Sales Invoice",
		"Purchase Invoice",
		"Expense Claim",
		"Customer",
		"Lead",
		"Quotation",
		"Sales Order",
		"Project",
		"Task",
		"Employee",
	];
	const REPORTS = ["Accounts Receivable", "Profit and Loss Statement"];

	function shortcuts() {
		const has_page = (frappe.boot.allowed_workspaces || []).some((p) => p.title === PAGE[1]);
		const items = [
			...(has_page ? [{ name: PAGE[1], route: PAGE }] : []),
			...DOCTYPES.filter((d) => frappe.model.can_read(d)).map((d) => ({
				name: d,
				route: ["List", d],
			})),
			...REPORTS.filter((r) => frappe.boot.user.all_reports?.[r]).map((r) => ({
				name: r,
				route: ["query-report", r],
			})),
		];
		// a high index keeps them above recent pages
		return items.map((item, i) => ({
			value: __(item.name),
			label: __(item.name),
			route: item.route,
			index: 1000 - i,
		}));
	}

	$(document).on("app_ready", () => {
		const utils = frappe.search?.utils;
		if (!utils) return;
		const recent = utils.get_recent_pages.bind(utils);
		utils.get_recent_pages = (text) => (text ? recent(text) : shortcuts().concat(recent(text)));
	});
})();
