frappe.listview_settings["File"] = Object.assign(frappe.listview_settings["File"] || {}, {
	add_fields: ["filemoor_key", "filemoor_storage"],
});

// The file manager draws its own rows, so a listview setting cannot add the icon.
if (!frappe.views.FileView.has_filemoor_icon) {
	const get_storage_icon = (file) => {
		const title = frappe.utils.escape_html(__("Stored in {0}", [file.filemoor_storage]));
		return `<span class="ml-2 text-muted" title="${title}">${frappe.utils.icon(
			"cloud",
			"sm"
		)}</span>`;
	};

	frappe.views.FileView = class FileMoorFileView extends frappe.views.FileView {
		static has_filemoor_icon = true;

		prepare_datum(file) {
			const row = super.prepare_datum(file);
			if (row.filemoor_key) {
				row.subject_html += get_storage_icon(row);
			}
			return row;
		}
	};
}
