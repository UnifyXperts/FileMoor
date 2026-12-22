// Adds "Large File" to the upload dialog. The browser sends the file straight to the bucket.

const API = "filemoor.filemoor.direct_upload";
const ICON = `<svg viewBox="0 0 30 30" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">
	<circle cx="15" cy="15" r="14.25" fill="var(--subtle-fg)" stroke="none"/>
	<path d="M15 19V10M11.500 13.500 15 10l3.500 3.500M9.500 21h11"/></svg>`;

$(document).on("app_ready", () => {
	if (!frappe.boot.filemoor_direct_uploads) return;
	frappe.require("file_uploader.bundle.js", () => {
		frappe.ui.FileUploader.UploadOptions.push({
			label: __("Large File"),
			icon: ICON,
			action: choose_file,
		});
	});
});

function choose_file({ dialog, doctype, docname, fieldname }) {
	const $input = $('<input type="file">').on("change", async () => {
		const [file] = $input[0].files;
		if (!file) return;
		dialog?.hide();
		try {
			const result = await upload(file, {
				doctype,
				docname,
				fieldname,
				folder: get_open_folder(),
			});
			show_result(result, { doctype, docname, fieldname });
		} finally {
			close_progress();
		}
	});
	$input.trigger("click");
}

async function upload(file, target) {
	const { upload, url } = await frappe.xcall(
		`${API}.start_upload`,
		{ file_name: file.name, size: file.size, ...target },
		"POST"
	);
	await send(file, url);
	return frappe.xcall(`${API}.finish_upload`, { upload }, "POST");
}

function send(file, url) {
	return new Promise((resolve, reject) => {
		const request = new XMLHttpRequest();
		const fail = () => {
			frappe.msgprint({
				title: __("Upload Failed"),
				message: __(
					"The bucket did not take the file. Ask a System Manager to check the storage in FileMoor."
				),
				indicator: "red",
			});
			reject(new Error("FileMoor upload failed"));
		};
		request.upload.onprogress = ({ loaded, total }) =>
			frappe.show_progress(
				__("Uploading"),
				loaded,
				total,
				frappe.utils.escape_html(file.name)
			);
		request.onload = () => (request.status < 300 ? resolve() : fail());
		request.onerror = fail;
		request.open("PUT", url);
		request.send(file);
	});
}

function show_result(file, { doctype, docname, fieldname }) {
	// The upload dialog does not say which form opened it
	// nosemgrep: frappe-cur-frm-usage
	const frm = cur_frm?.doctype === doctype && cur_frm?.docname === docname ? cur_frm : null;
	const field = fieldname && frm?.get_field(fieldname);
	if (field?.on_upload_complete) field.on_upload_complete(file);
	else if (frm) frm.attachments.attachment_uploaded(file);
	else cur_list?.refresh();
	frappe.show_alert({
		message: __("{0} is uploaded.", [frappe.utils.escape_html(file.file_name)]),
		indicator: "green",
	});
}

// Bootstrap ignores a hide while the window still opens, which happens with a quick upload.
function close_progress() {
	const progress = frappe.cur_progress;
	frappe.hide_progress();
	setTimeout(() => progress?.hide(), 500);
}

const get_open_folder = () => (cur_list?.doctype === "File" ? cur_list.current_folder : null);
