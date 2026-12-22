frappe.ui.form.on("FileMoor Move", {
	refresh(frm) {
		const API = "filemoor.filemoor.doctype.filemoor_move.filemoor_move";
		if (["Queued", "Running", "Stopping"].includes(frm.doc.status)) {
			const done = frm.doc.moved + frm.doc.failed;
			frm.dashboard.add_progress(__("Progress"), (100 * done) / (frm.doc.total || 1));
			frm.add_custom_button(__("Refresh"), () => frm.reload_doc());
		}
		if (["Queued", "Running"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Stop"), async () => {
				await frappe.xcall(`${API}.stop_move`, { name: frm.doc.name }, "POST");
				frm.reload_doc();
			});
		}
		const has_rest = frm.doc.status === "Stopped" || frm.doc.failed;
		if (has_rest && ["Stopped", "Failed", "Done"].includes(frm.doc.status)) {
			frm.add_custom_button(__("Move the Rest"), async () => {
				const name = await frappe.xcall(`${API}.start_move`, { values: frm.doc }, "POST");
				frappe.set_route("Form", "FileMoor Move", name);
			});
		}
	},
});
