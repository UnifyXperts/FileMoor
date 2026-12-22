// The page code is in public/js/filemoor. This file only starts it.
frappe.pages["filemoor-setup"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("FileMoor"),
		single_column: true,
	});
	wrapper.ready = new Promise((resolve) => {
		frappe.require(["filemoor.bundle.js", "filemoor.bundle.css"], () => {
			resolve(new filemoor.SetupPage(page));
		});
	});
};

frappe.pages["filemoor-setup"].on_page_show = function (wrapper) {
	wrapper.ready.then((setup) => setup.show(frappe.get_route()[1]));
};
