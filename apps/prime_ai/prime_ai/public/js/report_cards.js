// Report tables, charts and files. Values arrive as text and are only ever inserted as text.
import { table } from "./table";

const PREVIEW_ROWS = 20;

export function render_table(parent, data) {
	const card = $(`<div class="prime-ai-card"><div class="prime-ai-card-head"><strong dir="auto"></strong><small class="text-muted"></small></div></div>`).appendTo(parent);
	card.find("strong").text(data.title);
	card.find("small").text(__("{0} rows", [data.total]));
	if (data.chart?.labels?.length > 1) {
		const target = $(`<div class="prime-ai-chart" dir="ltr"></div>`).appendTo(card);
		setTimeout(() => {
			new frappe.Chart(target[0], {
				type: data.chart.type || "bar",
				height: 200,
				data: { labels: data.chart.labels, datasets: data.chart.datasets },
				axisOptions: { xAxisMode: "tick", shortenYAxisNumbers: 1 },
			});
		});
	}
	let shown = table(data.columns, data.rows.slice(0, PREVIEW_ROWS)).appendTo(card);
	const foot = $(`<div class="prime-ai-card-foot"></div>`).appendTo(card);
	if (data.rows.length > PREVIEW_ROWS) {
		$(`<button class="btn btn-xs btn-default"></button>`)
			.text(__("Show {0} rows", [data.rows.length]))
			.on("click", function () {
				const full = table(data.columns, data.rows);
				shown.replaceWith(full);
				shown = full;
				$(this).remove();
			})
			.appendTo(foot);
	}
	if (data.report) {
		$(`<a class="btn btn-xs btn-default"></a>`)
			.text(__("Open report"))
			.on("click", () => frappe.set_route("query-report", data.report, data.filters || {}))
			.appendTo(foot);
	}
	if (data.total > data.rows.length) {
		$(`<small class="text-muted"></small>`)
			.text(__("Showing the first {0}. Open the report to see all rows.", [data.rows.length]))
			.appendTo(foot);
	}
}

export function render_file(parent, file) {
	const card = $(`<div class="prime-ai-card"><div dir="auto"></div><div class="prime-ai-card-foot"></div></div>`).appendTo(parent);
	card.children().first().text(file.name);
	$(`<a class="btn btn-xs btn-default" download></a>`)
		.text(__("Download Excel"))
		.attr("href", file.url)
		.appendTo(card.children().last());
}
