frappe.query_reports["FileMoor Usage"] = {
	filters: [
		{
			fieldname: "storage",
			label: __("Storage"),
			fieldtype: "Link",
			options: "FileMoor Storage",
		},
	],
};
