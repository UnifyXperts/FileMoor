frappe.listview_settings["FileMoor Move"] = {
	get_indicator(doc) {
		const colors = { Done: "green", Failed: "red", Stopped: "gray", Stopping: "orange" };
		return [__(doc.status), colors[doc.status] || "blue", `status,=,${doc.status}`];
	},
};
