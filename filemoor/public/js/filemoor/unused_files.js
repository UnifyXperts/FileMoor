// Finds files in the bucket that nothing on this site uses, and deletes them if the user wants to.

import { escape, format_size } from "./parts.js";

const API = "filemoor.filemoor.unused";
const DELETE_BATCH = 200;
const MAX_SHOWN = 100;

export async function open_unused_files(storage, on_delete) {
	const dialog = new frappe.ui.Dialog({
		title: __("Unused Files in {0}", [storage]),
		size: "large",
		fields: [{ fieldtype: "HTML", fieldname: "list" }],
	});
	const $list = dialog.fields_dict.list.$wrapper;
	let is_open = true;
	dialog.onhide = () => (is_open = false);
	dialog.show();

	const unused = await scan(storage, (count) => {
		$list.html(`<p>${__("Looked at {0} files...", [count])}</p>`);
		return is_open;
	});
	if (!is_open) return;
	if (!unused.length)
		return $list.html(`<p>${__("Every file older than a day is in use.")}</p>`);
	render_list($list, unused);
	dialog.set_primary_action(__("Delete {0} Files", [unused.length]), () => {
		frappe.confirm(
			__(
				"Delete {0} files from the bucket? Unless the bucket keeps old versions, you cannot get them back. If you restored an old backup of this site, files that are newer than the backup are in this list too.",
				[unused.length]
			),
			async () => {
				const deleted = await delete_all(storage, unused);
				dialog.hide();
				frappe.show_alert({
					message: __("Deleted {0} files.", [deleted]),
					indicator: "green",
				});
				on_delete();
			}
		);
	});
}

async function scan(storage, on_progress) {
	const unused = [];
	let scanned = 0;
	for (const folder of ["private", "public"]) {
		let start_after = null;
		do {
			const page = await frappe.xcall(
				`${API}.find_unused`,
				{ storage, folder, start_after },
				"GET"
			);
			unused.push(...page.unused);
			scanned += page.scanned;
			start_after = page.next;
			if (!on_progress(scanned)) return unused;
		} while (start_after);
	}
	return unused;
}

async function delete_all(storage, unused) {
	let deleted = 0;
	for (let start = 0; start < unused.length; start += DELETE_BATCH) {
		const keys = unused.slice(start, start + DELETE_BATCH).map((item) => item.key);
		deleted += await frappe.xcall(`${API}.delete_unused`, { storage, keys }, "POST");
	}
	return deleted;
}

function render_list($list, unused) {
	const size = unused.reduce((sum, item) => sum + item.size, 0);
	const rows = unused
		.slice(0, MAX_SHOWN)
		.map(
			(item) =>
				`<tr><td>${escape(item.key)}</td><td class="fm-number">${format_size(
					item.size
				)}</td></tr>`
		);
	const rest = unused.length - rows.length;
	$list.html(`<p>${__("{0} files, {1}. No File record on this site uses them.", [
		unused.length,
		format_size(size),
	])}</p>
		<div class="fm-unused"><table class="fm-table"><tbody>${rows.join("")}</tbody></table></div>
		${rest > 0 ? `<p class="text-muted">${__("And {0} more.", [rest])}</p>` : ""}`);
}
