// The page code is in public/js/filemoor. This file only starts it.
frappe.pages["filemoor-bucket"].on_page_load = function (wrapper) {
	const page = frappe.ui.make_app_page({
		parent: wrapper,
		title: __("Bucket Files"),
		single_column: true,
	});
	wrapper.ready = new Promise((resolve) => {
		frappe.require(["filemoor.bundle.js", "filemoor.bundle.css"], () => {
			resolve(new filemoor.BucketPage(page));
		});
	});
};

frappe.pages["filemoor-bucket"].on_page_show = function (wrapper) {
	wrapper.ready.then((bucket) => bucket.show(frappe.get_route()[1]));
};
