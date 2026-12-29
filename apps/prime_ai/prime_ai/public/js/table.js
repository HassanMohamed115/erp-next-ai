// A plain table for cards. Values arrive as text and are only ever inserted as text.

export function table(columns, rows) {
	const el = $(`<div class="prime-ai-table"><table class="table table-bordered"><thead><tr></tr></thead><tbody></tbody></table></div>`);
	for (const c of columns) {
		$("<th></th>").text(c.label).toggleClass("text-right", !!c.number).appendTo(el.find("thead tr"));
	}
	for (const row of rows) {
		const tr = $("<tr></tr>").appendTo(el.find("tbody"));
		row.forEach((value, i) => {
			// Amounts can hold an Arabic currency symbol, which would otherwise reorder the number.
			const number = !!columns[i].number;
			$("<td></td>").attr("dir", number ? "ltr" : "auto").text(value ?? "").toggleClass("text-right", number).appendTo(tr);
		});
	}
	return el;
}
