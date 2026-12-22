frappe.ui.form.on("FileMoor Storage", {
	setup(frm) {
		frm.set_query("folders", () => ({ filters: { is_folder: 1 } }));
	},

	refresh(frm) {
		if (frm.is_new()) {
			frm.set_intro(
				__("The guided setup shows each step at the provider and tests the storage."),
				"blue"
			);
			frm.add_custom_button(__("Guided Setup"), () =>
				frappe.set_route("filemoor-setup", "new")
			);
			return;
		}
		frm.add_custom_button(__("Guided Setup"), () =>
			frappe.set_route("filemoor-setup", frm.doc.name)
		);
		frm.add_custom_button(__("Browse Files"), () =>
			frappe.set_route("filemoor-bucket", frm.doc.name)
		);
		frm.add_custom_button(__("Check"), () => check_storage(frm));
	},

	provider(frm) {
		if (frm.doc.provider === "Cloudflare R2") frm.set_value("region", "auto");
	},
});

async function check_storage(frm) {
	if (frm.is_dirty()) frappe.throw(__("Save the changes first."));
	const { results } = await frappe.xcall("filemoor.filemoor.setup.check_storage", {
		name: frm.doc.name,
	});
	const icons = { ok: "green", fail: "red", skipped: "gray" };
	frappe.msgprint({
		title: __("Storage Check"),
		message: results
			.map(
				({ label, status, message }) =>
					`<p><span class="indicator ${icons[status]}">${label}</span>${
						message ? `<br><span class="text-danger">${message}</span>` : ""
					}</p>`
			)
			.join(""),
	});
	frm.reload_doc();
}
