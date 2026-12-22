frappe.ui.form.on("File", {
	refresh(frm) {
		if (frm.is_new() || frm.doc.is_folder || !frm.fields_dict.filemoor_storage) return;

		if (frm.doc.filemoor_key) {
			replace_download_button(frm);
			frm.remove_custom_button(__("Optimize"));
			add_button(frm, __("Move to Another Storage"), () => choose_storage(frm));
			add_button(frm, __("Bring Back to This Server"), () => {
				frappe.confirm(
					__("Bring this file back to this server? It is deleted from the bucket."),
					() => move(frm, null)
				);
			});
		} else if (!/^https?:/.test(frm.doc.file_url || "")) {
			add_button(frm, __("Move to a Storage"), () => choose_storage(frm));
		}
	},
});

const add_button = (frm, label, action) => {
	if (frm.perm[0]?.write) frm.add_custom_button(label, action, __("Storage"));
};

// Opens the file through this site, which checks access and sends it as a download.
function replace_download_button(frm) {
	frm.remove_custom_button(__("Download"));
	frm.add_custom_button(__("Download"), () => {
		const file_name = encodeURIComponent(frm.doc.file_name.replace(/[/\\%?#]/g, "_"));
		window.open(`/file/${encodeURIComponent(frm.doc.name)}/${file_name}?download=1`);
	});
}

function choose_storage(frm) {
	frappe.prompt(
		{
			fieldtype: "Link",
			fieldname: "storage",
			label: __("Storage"),
			options: "FileMoor Storage",
			reqd: 1,
			get_query: () => ({
				filters: { enabled: 1, name: ["!=", frm.doc.filemoor_storage || ""] },
			}),
		},
		({ storage }) => move(frm, storage),
		__("Move {0}", [frm.doc.file_name]),
		__("Move")
	);
}

async function move(frm, storage) {
	await frm.set_value("filemoor_storage", storage);
	await frm.save();
}
