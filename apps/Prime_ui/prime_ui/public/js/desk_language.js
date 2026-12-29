// Puts what Frappe has already drawn into the new language, without redrawing it.
// Only interface text is touched: never record values, inputs or anything a user typed.
(() => {
	const LABELS = [
		".control-label",
		".section-head",
		".form-tabs .nav-link",
		".form-section .help-box",
		".grid-heading-row .static-area",
		".grid-buttons button",
		".btn",
		".dropdown-item",
		".menu-item-label",
		".indicator-pill",
		".title-text",
		"#navbar-breadcrumbs a",
		".widget-title",
		".widget .link-text",
		".ce-header",
		".list-row-head .level-item",
		".list-row-head .list-subject",
		".list-sidebar .sidebar-label",
		".list-sidebar .list-link",
		".form-sidebar .sidebar-label",
		".form-sidebar .form-sidebar-stats",
		".comment-input-header",
		".no-result p",
		".filter-label",
		".checkbox .label-area",
		"select option",
	].join(",");
	const SKIP = ".pui-sidebar, .prime-ai, .pui-hero, .ql-editor, .modal .msgprint, textarea";
	const sources = new WeakMap(); // text node -> its English text

	function translate_desk(previous) {
		// one translation may come from several English texts: a record type's own name wins
		const english = new Map();
		const doctypes = new Set(frappe.boot.user.can_read);
		Object.entries(previous).forEach(([source, text]) => {
			if (!english.has(text) || doctypes.has(source)) english.set(text, source);
		});
		// "New Customer" is built from two texts, so it is not a translation of its own
		const [before, after] = (previous["New {0}"] || "New {0}").split("{0}");
		const fresh_title = (shown) => {
			if (!shown.startsWith(before) || !shown.endsWith(after)) return null;
			const name = shown.slice(before.length, shown.length - after.length);
			const doctype = english.get(name) || name;
			return doctypes.has(doctype) ? __("New {0}", [__(doctype)]) : null;
		};
		const convert = (owner, text) => {
			const shown = text.trim();
			if (!shown) return null;
			const known = sources.get(owner);
			const source =
				known && (previous[known] || known) === shown ? known : english.get(shown) || shown;
			const next = fresh_title(shown) || __(source);
			if (next === shown) return null;
			sources.set(owner, source);
			return text.replace(shown, () => next);
		};

		// field labels keep their exact English source, so they need no guessing
		document.querySelectorAll(".form-page [data-fieldname], .modal [data-fieldname]").forEach((el) => {
			const df = $(el).data("fieldobj")?.df || el.fieldobj?.df;
			const label = df?.label && el.querySelector(".control-label, .label-area");
			const node = label && [...label.childNodes].find((n) => n.nodeType === 3 && n.data.trim());
			if (node) sources.set(node, df.label);
		});

		// a saved record's own name can look like an interface word
		const record = (el) =>
			frappe.get_route()?.[0] === "Form" &&
			!window.cur_frm?.is_new() &&
			(el.matches(".title-text") || el.closest("#navbar-breadcrumbs .disabled"));

		document.querySelectorAll(LABELS).forEach((el) => {
			if (el.closest(SKIP) || record(el)) return;
			if (el.matches("option") && !el.hasAttribute("value")) el.setAttribute("value", el.value);
			// the underlined shortcut letter splits a button's word in two
			el.querySelectorAll(".alt-underline").forEach((letter) => {
				letter.parentElement.textContent = letter.parentElement.textContent;
			});
			const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
			while (walker.nextNode()) {
				const next = convert(walker.currentNode, walker.currentNode.data);
				if (next !== null) walker.currentNode.data = next;
			}
		});
		document.querySelectorAll("[placeholder]").forEach((el) => {
			if (el.closest(".pui-sidebar, .prime-ai")) return;
			const next = convert(el, el.placeholder || "");
			if (next !== null) el.placeholder = next;
		});
	}

	frappe.provide("frappe.prime_ui");
	frappe.prime_ui.translate_desk = translate_desk;
})();
