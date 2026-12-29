// Left sidebar listing every workspace the user is allowed to open.
(() => {
	// The AI assistant is a page of the prime_ai app. Without that app, or for a user who may not use it,
	// there is no link to it and the ERP opens on the normal workspace.
	const ASSISTANT = "ai-assistant";
	const has_assistant = !!frappe.boot.prime_ai?.available;
	// a site still in the setup wizard keeps its own home
	if (has_assistant && frappe.boot.home_page !== "setup-wizard") {
		frappe.boot.home_page = ASSISTANT;
		// Frappe turns an empty route (logo, brand, Home) into the default workspace; keep it at /app
		const make_url = frappe.router.make_url;
		frappe.router.make_url = function (params) {
			return params.length ? make_url.call(this, params) : "/app";
		};
	}

	const slug = (text) => frappe.router.slug(text);
	const href = (page) => "/app/" + (page.public ? "" : "private/") + slug(page.title);

	function group_label(page) {
		if (!page.public) return "My Workspaces";
		const app = (frappe.boot.module_app || {})[frappe.scrub(page.module || "")];
		const names = { frappe: "System", erpnext: "ERPNext", hrms: "HR", prime_bricks: "Prime Bricks" };
		return names[app] || (app ? frappe.unscrub(app) : "Main");
	}

	const svg = (body) =>
		`<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${body}</svg>`;
	const ICONS = {
		globe: svg('<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c3 3 3 15 0 18M12 3c-3 3-3 15 0 18"/>'),
		moon: svg('<path d="M20 14.5A8.5 8.5 0 0 1 9.5 4 8.5 8.5 0 1 0 20 14.5z"/>'),
		sun: svg('<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M2 12h2M20 12h2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>'),
		chevron: svg('<path d="m9 6 6 6-6 6"/>'),
		sparkles: svg('<path d="M11 4l1.8 5.2L18 11l-5.2 1.8L11 18l-1.8-5.2L4 11l5.2-1.8z"/><path d="M19 3v4M17 5h4"/>'),
		panel: svg('<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M9 4v16"/>'),
	};
	const COLLAPSED = "pui-collapsed";

	const icon_button = (classes, label, icon) =>
		$(`<button type="button" class="${classes}"></button>`)
			.attr({ title: label, "aria-label": label })
			.html(icon);

	// swap a Frappe stylesheet for its left-to-right or right-to-left twin
	function swap_styles(rtl) {
		const assets = frappe.boot.assets_json;
		document.querySelectorAll('link[rel="stylesheet"]').forEach((old) => {
			const path = new URL(old.href).pathname;
			const name = Object.keys(assets).find((key) => key.endsWith(".css") && assets[key] === path);
			const target = name && assets[(rtl ? "rtl_" : "") + name.replace(/^rtl_/, "")];
			if (!target || target === path) return;
			const fresh = old.cloneNode();
			fresh.href = target;
			// the old one stays until the new one is ready, so the page never shows unstyled
			fresh.addEventListener("load", () => old.remove());
			old.after(fresh);
		});
	}

	let switching = false;
	async function toggle_language() {
		if (switching) return;
		switching = true;
		const language = frappe.boot.lang === "ar" ? "en" : "ar";
		try {
			const [messages] = await Promise.all([
				frappe.xcall("prime_ui.api.messages", { language }),
				frappe.xcall("prime_ui.api.set_language", { language }),
			]);
			const previous = frappe._messages;
			frappe._messages = messages;
			frappe.boot.lang = language;
			const rtl = language === "ar";
			document.documentElement.lang = language;
			document.documentElement.dir = rtl ? "rtl" : "ltr";
			swap_styles(rtl);
			relabel();
			frappe.prime_ui.translate_desk(previous);
			// the assistant (prime_ai) and the ADVIXS page redraw their own text
			$(document).trigger("pui:language");
		} finally {
			switching = false;
		}
	}

	function relabel() {
		const name = (node, text) => $(node).attr({ title: text, "aria-label": text });
		name(".pui-lang", language_name());
		name(".pui-theme", __("Toggle Theme"));
		name(".pui-toggle", __("Toggle Sidebar"));
		$("#pui-sidebar").attr("aria-label", __("Menu"));
		$(".pui-search").attr({ placeholder: __("Search menu"), "aria-label": __("Search menu") });
		$(".pui-group").each(function () {
			$(this).children("span").text(__(this.dataset.group));
		});
		$(".pui-link").each(function () {
			const title = __(this.dataset.page);
			$(this).attr("title", title).children("span").text(title);
		});
	}

	const language_name = () => (frappe.boot.lang === "ar" ? "English" : "العربية");

	const is_dark = () => document.documentElement.getAttribute("data-theme") === "dark";

	function toggle_theme() {
		const theme = is_dark() ? "Light" : "Dark";
		document.documentElement.setAttribute("data-theme-mode", theme.toLowerCase());
		frappe.ui.set_theme();
		frappe.xcall("frappe.core.doctype.user.user.switch_theme", { theme });
	}

	// language and theme icons in the top bar
	function add_top_icons() {
		const bar = $(".navbar .navbar-collapse > .navbar-nav");
		if (!bar.length || bar.find(".pui-lang").length) return;
		const lang = icon_button("btn-reset nav-link pui-icon pui-lang", language_name(), ICONS.globe);
		const theme = icon_button("btn-reset nav-link pui-icon pui-theme", __("Toggle Theme"), "");
		const paint = () => theme.html(is_dark() ? ICONS.sun : ICONS.moon);
		paint();
		new MutationObserver(paint).observe(document.documentElement, {
			attributes: true,
			attributeFilter: ["data-theme"],
		});
		lang.on("click", toggle_language);
		theme.on("click", toggle_theme);
		const item = (node) => $('<li class="nav-item"></li>').append(node);
		bar.prepend(item(lang), item(theme));
	}

	function link(page, depth) {
		const a = $(`<a class="pui-link"></a>`)
			.attr({ href: href(page), title: __(page.title), "data-page": page.title })
			.css("--depth", depth);
		a.append(frappe.utils.icon(page.icon || "folder-normal", "md"));
		a.append($("<span></span>").text(__(page.title)));
		return a;
	}

	// same markup as a workspace link, so it gets the same hover, active and collapsed styles
	function assistant_link() {
		const title = __("AI Assistant");
		const a = $(`<a class="pui-link"></a>`).attr({ href: "/app/" + ASSISTANT, title, "data-page": "AI Assistant" });
		a.append($(ICONS.sparkles).addClass("icon icon-md pui-ai-mark"), $("<span></span>").text(title));
		return a;
	}

	const CLOSED = "pui-closed-groups";
	const closed_groups = () => new Set(JSON.parse(localStorage.getItem(CLOSED) || "[]"));

	function set_group(header, open) {
		header.attr("aria-expanded", open).next(".pui-group-links").prop("hidden", !open);
	}

	function group_header(label) {
		const header = $(`<button type="button" class="pui-group"><span></span></button>`);
		header.find("span").text(__(label));
		header.append(ICONS.chevron);
		header.on("click", () => {
			const closed = closed_groups();
			const open = header.attr("aria-expanded") !== "true";
			open ? closed.delete(label) : closed.add(label);
			localStorage.setItem(CLOSED, JSON.stringify([...closed]));
			set_group(header, open);
		});
		return header.attr("data-group", label);
	}

	function build() {
		const pages = (frappe.boot.allowed_workspaces || []).filter((p) => !p.is_hidden);
		if (!pages.length || $(".pui-sidebar").length) return;

		const sidebar = $(`<aside class="pui-sidebar">
			<div class="pui-head"><a class="pui-brand" href="/app"><img alt=""><span></span></a></div>
			<input type="search" class="pui-search">
			<nav></nav>
		</aside>`);
		sidebar.find("img").attr("src", frappe.boot.app_logo_url);
		const app_name = frappe.boot.sysdefaults?.app_name;
		sidebar.find(".pui-brand span").text(app_name && app_name !== "Frappe" ? app_name : "PRIME BRICKS");

		const titles = new Set(pages.map((p) => p.title));
		const groups = new Map();
		const add = (nav, page, depth, seen) => {
			if (seen.has(page)) return;
			seen.add(page);
			nav.append(link(page, depth));
			pages
				.filter((c) => c.parent_page === page.title && c.public === page.public)
				.forEach((c) => add(nav, c, depth + 1, seen));
		};
		pages
			.filter((p) => !p.parent_page || !titles.has(p.parent_page))
			.forEach((p) => {
				const label = group_label(p);
				if (!groups.has(label)) groups.set(label, []);
				groups.get(label).push(p);
			});
		const seen = new Set();
		const closed = closed_groups();
		if (has_assistant) sidebar.find("nav").append(assistant_link());
		groups.forEach((items, label) => {
			const header = group_header(label);
			const links = $(`<div class="pui-group-links"></div>`);
			sidebar.find("nav").append(header, links);
			items.forEach((p) => add(links, p, 0, seen));
			set_group(header, !closed.has(label));
		});

		sidebar.attr({ id: "pui-sidebar", "aria-label": __("Menu") });
		sidebar
			.find(".pui-search")
			.attr({ placeholder: __("Search menu"), "aria-label": __("Search menu") })
			.on("input", function () {
				const query = this.value.trim().toLowerCase();
				sidebar.find(".pui-link").each(function () {
					this.hidden = !this.title.toLowerCase().includes(query);
				});
				sidebar.find(".pui-group").prop("hidden", !!query);
				// searching looks inside closed sections too
				const closed = closed_groups();
				sidebar.find(".pui-group").each(function () {
					set_group($(this), !!query || !closed.has(this.dataset.group));
				});
			});

		$("body").append(sidebar, `<div class="pui-backdrop"></div>`);
		add_toggle();
		frappe.router.on("change", () => {
			set_drawer(false);
			mark_active();
		});
		mark_active();
	}

	// the button sits in the sidebar header; below 1024px a second one in the top bar opens the drawer
	const desktop = window.matchMedia("(min-width: 1024px)");

	function sync_toggle() {
		const open = desktop.matches ? !$("body").hasClass(COLLAPSED) : $("body").hasClass("pui-open");
		$(".pui-toggle").attr("aria-expanded", open);
	}

	function set_drawer(open) {
		$("body").toggleClass("pui-open", open);
		sync_toggle();
	}

	function add_toggle() {
		$("body").toggleClass(COLLAPSED, !!localStorage.getItem(COLLAPSED));
		const make = () =>
			icon_button("pui-toggle pui-icon", __("Toggle Sidebar"), ICONS.panel).attr(
				"aria-controls",
				"pui-sidebar"
			);
		const opener = make().addClass("pui-opener");
		$(".navbar > .container").prepend(opener);
		$(".pui-head").append(make());
		$(".pui-toggle").on("click", () => {
			if (!desktop.matches) return set_drawer(!$("body").hasClass("pui-open"));
			const collapsed = !$("body").hasClass(COLLAPSED);
			$("body").toggleClass(COLLAPSED, collapsed);
			localStorage.setItem(COLLAPSED, collapsed ? "1" : "");
			sync_toggle();
		});
		$("body").on("click", ".pui-backdrop, .pui-sidebar a", () => set_drawer(false));
		$(document).on("keydown", (e) => {
			if (e.key === "Escape" && $("body").hasClass("pui-open")) {
				set_drawer(false);
				opener.trigger("focus");
			}
		});
		desktop.addEventListener("change", () => set_drawer(false));
		sync_toggle();
	}

	function mark_active() {
		// still null at app_ready; an error here would stop every later app_ready handler
		const route = frappe.get_route() || [];
		$("body").toggleClass("pui-shell", route[0] !== "setup-wizard");
		const current =
			route[0] === "Workspaces"
				? "/app/" + (route[1] === "private" ? "private/" + slug(route[2] || "") : slug(route[1] || ""))
				: // the assistant is also the home screen, at / and /app
					window.location.pathname.replace(/^\/(app\/?)?$/, "/app/" + ASSISTANT);
		$(".pui-link").each(function () {
			$(this).toggleClass("active", $(this).attr("href") === current);
		});
		// the section holding the current page is always shown
		set_group($(".pui-link.active").closest(".pui-group-links").prev(".pui-group"), true);
	}

	$(document).on("app_ready", () => {
		add_top_icons();
		build();
	});
})();
