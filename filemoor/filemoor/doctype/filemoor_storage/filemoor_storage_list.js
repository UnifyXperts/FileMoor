frappe.listview_settings["FileMoor Storage"] = {
	add_fields: ["enabled", "setup_complete"],

	get_indicator(doc) {
		if (!doc.setup_complete) return [__("Setup Not Finished"), "orange", "setup_complete,=,0"];
		return doc.enabled
			? [__("On"), "green", "enabled,=,1"]
			: [__("Off"), "gray", "enabled,=,0"];
	},

	primary_action: () => frappe.set_route("filemoor-setup", "new"),

	onload(listview) {
		listview.page.add_inner_button(__("FileMoor Setup"), () =>
			frappe.set_route("filemoor-setup")
		);
	},
};
