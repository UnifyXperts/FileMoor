// The backups of this site that a storage holds.

import { escape, format_size } from "./parts.js";

const API = "filemoor.filemoor.backups";

export async function open_backups(storage) {
	const dialog = new frappe.ui.Dialog({
		title: __("Backups in {0}", [storage]),
		size: "large",
		fields: [{ fieldtype: "HTML", fieldname: "list" }],
		primary_action_label: __("Back Up Now"),
		primary_action: async () => {
			await frappe.xcall(`${API}.back_up_now`, { storage }, "POST");
			dialog.hide();
			frappe.show_alert(
				__("The backup runs in the background. It is in this list when it is done.")
			);
		},
	});
	const $list = dialog.fields_dict.list.$wrapper.html(
		`<p class="text-muted">${__("Loading...")}</p>`
	);
	dialog.show();
	const backups = await frappe.xcall(`${API}.get_backups`, { storage }, "GET");
	if (!backups.length) return $list.html(`<p class="text-muted">${__("No backups yet.")}</p>`);
	$list.html(
		backups
			.map(
				({ name, size, files }) => `<div class="fm-backup">
				<div><strong>${format_name(name)}</strong><div class="text-muted">${format_size(size)}</div></div>
				<div>${files.map((file) => get_file_button(name, file)).join("")}</div>
			</div>`
			)
			.join("")
	);
	$list.on("click", "[data-file]", async (event) => {
		const { backup, file } = event.currentTarget.dataset;
		const url = await frappe.xcall(
			`${API}.get_download_link`,
			{ storage, backup, file },
			"POST"
		);
		window.location.assign(url);
	});
}

function get_file_button(backup, { name, size }) {
	const label = [
		["-database", __("Database")],
		["-site_config", __("Site config")],
		["-private-files", __("Private files")],
		["-files", __("Public files")],
	].find(([part]) => name.includes(part))?.[1];
	return `<button type="button" class="fm-edit" data-backup="${escape(
		backup
	)}" data-file="${escape(name)}">
		${label || escape(name)}</button> <span class="text-muted">${format_size(size)}</span><br>`;
}

// 20261222_143000 in the time zone of the site
const format_name = (name) =>
	frappe.datetime.str_to_user(moment(name, "YYYYMMDD_HHmmss").format("YYYY-MM-DD HH:mm:ss"));
