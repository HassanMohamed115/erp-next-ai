// The ADVIXS Manager workspace as a dashboard: header with quick actions, colored
// sections, an icon and a record count on each shortcut. Display only: the
// workspace record is not changed, and counts are read with the user's permissions.
(() => {
	const ROUTE = "Workspaces/ADVIXS Manager";
	const svg = (body) =>
		`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
	const I = {
		book: '<path d="M5 4h13v16H7a2 2 0 0 1-2-2zM5 18a2 2 0 0 1 2-2h11M9 8h5"/>',
		swap: '<path d="M7 7h13l-3-3M17 17H4l3 3"/>',
		bill: '<path d="M6 3h12v18l-3-2-3 2-3-2-3 2zM9 8h6M9 12h6"/>',
		wallet: '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M3 10h18M16 15h2"/>',
		bank: '<path d="M3 10l9-6 9 6M5 10v8M10 10v8M14 10v8M19 10v8M3 20h18"/>',
		chart: '<path d="M4 19V5M4 19h16M8 15l4-4 3 3 5-6"/>',
		people: '<circle cx="9" cy="8" r="3"/><path d="M3 20c0-3 3-5 6-5s6 2 6 5M16 5a3 3 0 0 1 0 6M18 15c2 1 3 3 3 5"/>',
		clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
		send: '<path d="M21 3L10 14M21 3l-7 18-4-7-7-4z"/>',
		folder: '<path d="M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
		check: '<rect x="4" y="4" width="16" height="16" rx="3"/><path d="M8 12l3 3 5-6"/>',
		repeat: '<path d="M4 11a8 8 0 0 1 14-5l2 2M20 4v4h-4M20 13a8 8 0 0 1-14 5l-2-2M4 20v-4h4"/>',
		card: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="11" r="2"/><path d="M6 16c1-2 5-2 6 0M15 10h3M15 14h3"/>',
		target: '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/>',
		cart: '<path d="M3 4h2l2 11h11l2-8H6"/><circle cx="9" cy="19" r="1.5"/><circle cx="17" cy="19" r="1.5"/>',
		plus: '<path d="M12 5v14M5 12h14"/>',
	};
	// shortcut label as stored in the workspace: [doctype, icon]; a null doctype is a report
	const TILES = {
		"قيود اليومية": ["Journal Entry", I.book],
		"سندات الدفع والقبض": ["Payment Entry", I.swap],
		"فواتير المشتريات (المصروفات)": ["Purchase Invoice", I.bill],
		"مطالبات المصروفات": ["Expense Claim", I.wallet],
		"الحسابات البنكية": ["Bank Account", I.bank],
		"الأرباح والخسائر": [null, I.chart],
		"العملاء": ["Customer", I.people],
		"فواتير المبيعات (الإيرادات)": ["Sales Invoice", I.bill],
		"مستحقات العملاء": [null, I.clock],
		"طلبات الدفع": ["Payment Request", I.send],
		"المشروعات": ["Project", I.folder],
		"المهام": ["Task", I.check],
		"سجلات الوقت": ["Timesheet", I.clock],
		"ملخص المشروعات": [null, I.chart],
		"الاشتراكات": ["Subscription", I.repeat],
		"خطط الاشتراك": ["Subscription Plan", I.card],
		"الموظفون": ["Employee", I.card],
		"الحضور": ["Attendance", I.check],
		"قسائم الراتب": ["Salary Slip", I.wallet],
		"العملاء المحتملون": ["Lead", I.target],
		"الفرص البيعية": ["Opportunity", I.target],
		"عروض الأسعار": ["Quotation", I.bill],
		"أوامر البيع": ["Sales Order", I.cart],
		"المتابعات": ["ToDo", I.check],
	};
	const QUICK = ["Journal Entry", "Payment Entry", "Sales Invoice", "Customer"];

	const counts = new Map(); // doctype -> { at, request }
	function count(doctype) {
		let hit = counts.get(doctype);
		if (!hit || Date.now() - hit.at > 60000) {
			hit = { at: Date.now(), request: Promise.resolve(frappe.db.count(doctype)) };
			counts.set(doctype, hit);
		}
		return hit.request;
	}

	const el = (tag, className, text) => {
		const node = document.createElement(tag);
		node.className = className;
		if (text) node.textContent = text;
		return node;
	};
	const button = (className, label, onClick) => {
		const node = el("button", className);
		node.type = "button";
		node.title = label;
		node.setAttribute("aria-label", label);
		node.addEventListener("click", (event) => {
			event.stopPropagation(); // the tile behind would open the list
			onClick();
		});
		return node;
	};

	function header() {
		const hero = el("div", "pui-hero");
		const text = el("div", "pui-hero-text");
		// the page title already names this screen
		text.append(el("p", "", __("Finance, customers, projects, staff and sales in one place")));
		const actions = el("div", "pui-hero-actions");
		QUICK.filter((d) => frappe.model.can_create(d)).forEach((doctype) => {
			const label = __("New {0}", [__(doctype)]);
			const action = button("pui-action", label, () => frappe.new_doc(doctype));
			action.innerHTML = svg(I.plus);
			action.append(el("span", "", label));
			actions.append(action);
		});
		hero.append(text, actions, el("nav", "pui-jumps"));
		return hero;
	}

	function decorate_tile(tile, section) {
		const title = tile.querySelector(".widget-title");
		if (!title || tile.querySelector(".pui-chip")) return;
		const name = title.textContent.trim();
		const entry = Object.entries(TILES).find(([label]) => __(label) === name || label === name);
		const [doctype, icon] = entry ? entry[1] : [null, I.folder];
		tile.dataset.puiSection = section;
		const chip = el("span", "pui-chip");
		chip.innerHTML = svg(icon);
		tile.prepend(chip);
		if (!doctype || !frappe.model.can_read(doctype)) return;
		const badge = el("span", "pui-count");
		tile.append(badge);
		count(doctype).then(
			(total) => {
				badge.textContent = new Intl.NumberFormat(frappe.boot.lang).format(total);
				badge.title = __("{0} records", [total]);
			},
			() => badge.remove()
		);
		if (frappe.model.can_create(doctype)) {
			const add = button("pui-new", __("New {0}", [__(doctype)]), () => frappe.new_doc(doctype));
			add.innerHTML = svg(I.plus);
			tile.append(add);
		}
	}

	function decorate() {
		const page = document.querySelector("#page-Workspaces");
		if (!page) return;
		if (document.body.getAttribute("data-route") !== ROUTE) {
			page.querySelector(".pui-hero")?.remove();
			return;
		}
		const editor = page.querySelector(".codex-editor");
		if (!editor || !editor.querySelector(".ce-block")) return;
		// outside the editor, so it is never saved into the workspace
		let hero = page.querySelector(".pui-hero");
		if (!hero) {
			hero = header();
			(editor.closest(".editor-js-container") || editor).before(hero);
		}
		const jumps = hero.querySelector(".pui-jumps");
		let section = -1;
		const headings = [];
		editor.querySelectorAll(".ce-block").forEach((block) => {
			const heading = block.querySelector(".ce-header");
			if (heading) {
				section++;
				block.classList.add("pui-section");
				headings.push([heading.textContent.trim(), block]);
			}
			if (section < 0) return;
			block.dataset.puiSection = section % 6;
			const tile = block.querySelector(".shortcut-widget-box");
			if (!tile) return;
			block.classList.add("pui-tile");
			decorate_tile(tile, section % 6);
		});
		const key = headings.map(([name]) => name).join("|");
		if (jumps.dataset.key === key) return;
		jumps.dataset.key = key;
		jumps.replaceChildren(
			...headings.map(([name, block], i) => {
				const jump = button("pui-jump", name, () =>
					block.scrollIntoView({ behavior: "smooth", block: "center" })
				);
				jump.dataset.puiSection = i % 6;
				jump.textContent = name;
				return jump;
			})
		);
	}

	let queued = false;
	const schedule = () => {
		if (queued) return;
		queued = true;
		requestAnimationFrame(() => {
			queued = false;
			decorate();
		});
	};

	$(document).on("app_ready", () => {
		new MutationObserver(schedule).observe(document.body, {
			childList: true,
			subtree: true,
			attributes: true,
			attributeFilter: ["data-route"],
		});
		schedule();
	});
	$(document).on("pui:language", () => {
		document.querySelector("#page-Workspaces .pui-hero")?.remove();
		schedule();
	});
})();
