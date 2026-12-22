// The small pieces that the FileMoor pages share. Each returns markup, or fills an element.

export const API = "filemoor.filemoor.setup";
export const escape = (text) => frappe.utils.escape_html(String(text ?? ""));
export const format_size = (size) =>
	size >= 1024 ? `${frappe.form.formatters.FileSize(size)}B` : `${size || 0} B`;

export const call = (method, args, type = "POST") => frappe.xcall(`${API}.${method}`, args, type);

export function get_status_badge({ enabled, setup_complete }) {
	if (!setup_complete)
		return frappe.ui.badge.html({ label: __("Setup Not Finished"), theme: "orange" });
	return enabled
		? frappe.ui.badge.html({ label: __("On"), theme: "green" })
		: frappe.ui.badge.html({ label: __("Off"), theme: "gray" });
}

// Numbered instructions. A code block gets a Copy button.
export function render_guide($parent, title, steps) {
	const rows = steps.map(
		({ text, link, code, note }) => `<li>
			<div>${escape(text)}
				${
					link
						? `<a class="fm-link" href="${escape(
								link[1]
						  )}" target="_blank" rel="noopener noreferrer">${escape(
								link[0]
						  )}${frappe.utils.icon("external-link", "xs")}</a>`
						: ""
				}
			</div>
			${
				code
					? `<div class="fm-code"><pre>${escape(code)}</pre>${frappe.ui.button.html({
							label: __("Copy"),
							size: "xs",
							variant: "outline",
							css_class: "fm-copy",
					  })}</div>`
					: ""
			}
			${note ? `<div class="fm-note">${escape(note)}</div>` : ""}
		</li>`
	);
	$parent.html(
		`<h4 class="fm-side-title">${escape(title)}</h4><ol class="fm-guide">${rows.join("")}</ol>`
	);
	$parent.find(".fm-copy").on("click", (event) => {
		frappe.utils.copy_to_clipboard($(event.currentTarget).siblings("pre").text());
	});
}

// Large radio options. on_change gets the value.
export function render_choices($parent, { label, options, value, on_change }) {
	const $group = $(
		`<div class="fm-choices" role="radiogroup" aria-label="${escape(label)}"></div>`
	);
	options.forEach((option) => {
		$(`<button type="button" class="fm-choice" role="radio">
			${option.icon ? `<span class="fm-choice-icon">${frappe.utils.icon(option.icon, "md")}</span>` : ""}
			<span><span class="fm-choice-label">${escape(option.label || option.value)}</span>
			<span class="fm-choice-text">${escape(option.text)}</span></span>
		</button>`)
			.prop("disabled", Boolean(option.disabled))
			.attr("aria-checked", String(option.value === value))
			.on("click", (event) => {
				$group.children().attr("aria-checked", "false");
				$(event.currentTarget).attr("aria-checked", "true");
				on_change(option.value);
			})
			.appendTo($group);
	});
	return $group.appendTo($parent);
}

export function render_checks($parent, results) {
	const icons = { ok: "circle-check", fail: "circle-x", skipped: "circle-dashed" };
	const states = { ok: __("Passed"), fail: __("Failed"), skipped: __("Not checked") };
	$parent.html(
		`<ul class="fm-checks">${results
			.map(
				({ label, status, message }) => `<li class="${status}">
				<span class="fm-check-icon" title="${states[status]}">${frappe.utils.icon(
					icons[status],
					"sm"
				)}</span>
				<span>${escape(label)}${message ? `<span class="fm-check-problem">${message}</span>` : ""}</span>
			</li>`
			)
			.join("")}</ul>`
	);
}

export function make_field($parent, df, value) {
	const control = frappe.ui.form.make_control({
		parent: $("<div>").appendTo($parent),
		df,
		render_input: true,
	});
	control.set_value(value ?? "");
	return control;
}

// The provider's side on the left, this site's side on the right.
export function make_sides($body) {
	const $sides = $(`<div class="fm-sides">
		<div class="fm-side fm-there"></div>
		<div class="fm-side fm-here"><h4 class="fm-side-title">${__("Here")}</h4></div>
	</div>`).appendTo($body);
	return [$sides.find(".fm-there"), $sides.find(".fm-here")];
}
