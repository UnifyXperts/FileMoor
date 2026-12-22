// Moving many files: the dialog that starts a move, and the progress of the moves that run.

import { escape } from "./parts.js";

const API = "filemoor.filemoor.doctype.filemoor_move.filemoor_move";
const POLL_MS = 3000;

export function open_move_dialog(storages, on_start) {
	const here = __("This server");
	const places = [here, ...storages.filter((each) => each.enabled).map((each) => each.name)];
	let is_ready = false;
	const dialog = new frappe.ui.Dialog({
		title: __("Move Files"),
		fields: [
			{
				fieldtype: "Select",
				fieldname: "from",
				label: __("From"),
				options: places,
				default: here,
				onchange: count,
			},
			{ fieldtype: "Column Break" },
			{
				fieldtype: "Select",
				fieldname: "to",
				label: __("To"),
				options: places,
				default: get_main_storage(storages),
				onchange: count,
			},
			{
				fieldtype: "Section Break",
				label: __("Only these files (optional)"),
			},
			{
				fieldtype: "Link",
				fieldname: "folder",
				label: __("Folder"),
				options: "File",
				get_query: () => ({ filters: { is_folder: 1 } }),
				description: __("With its subfolders."),
				onchange: count,
			},
			{
				fieldtype: "Link",
				fieldname: "file_doctype",
				label: __("Attached to DocType"),
				options: "DocType",
				onchange: count,
			},
			{ fieldtype: "Column Break" },
			{
				fieldtype: "Int",
				fieldname: "older_than_days",
				label: __("Older than (days)"),
				onchange: count,
			},
			{ fieldtype: "Section Break" },
			{ fieldtype: "HTML", fieldname: "summary" },
		],
		primary_action_label: __("Move Files"),
		primary_action: async () => {
			await frappe.xcall(`${API}.start_move`, { values: get_values() }, "POST");
			dialog.hide();
			on_start();
		},
	});
	const get_values = () => {
		const { from, to, ...rest } = dialog.get_values(true);
		return {
			...rest,
			from_storage: from === here ? "" : from,
			to_storage: to === here ? "" : to,
		};
	};
	let latest = 0;
	async function count() {
		if (!is_ready) return; // the defaults of the fields also call this
		const request = ++latest;
		const values = get_values();
		const is_same = values.from_storage === values.to_storage;
		const files = is_same ? 0 : await frappe.xcall(`${API}.count_files`, { values }, "POST");
		if (request !== latest) return;
		const message = is_same
			? __("Select two different places.")
			: __("{0} files match. They move in the background, and old links keep working.", [
					files,
			  ]);
		dialog.fields_dict.summary.$wrapper.html(`<p>${message}</p>`);
		dialog.get_primary_btn().prop("disabled", !files);
	}
	dialog.show();
	is_ready = true;
	count();
}

// Draws the running moves in $parent and keeps them up to date until all are finished.
export function watch_moves($parent, moves, on_finish) {
	render_moves($parent, moves);
	if (!moves.length) return;
	setTimeout(async () => {
		if (!$parent.closest("body").length) return; // the page shows something else now
		if (!$parent.is(":visible")) return watch_moves($parent, moves, on_finish);
		const next = await frappe.xcall(`${API}.get_active_moves`, {}, "GET");
		if (next.length < moves.length) return on_finish();
		watch_moves($parent, next, on_finish);
	}, POLL_MS);
}

function render_moves($parent, moves) {
	$parent.html(
		moves.map((move) => {
			const done = move.moved + move.failed;
			const percent = Math.min(100, Math.round((100 * done) / (move.total || 1)));
			const names = [move.from_storage, move.to_storage].map((name) =>
				escape(name || __("This server"))
			);
			const failed = move.failed ? ` · ${__("{0} failed", [move.failed])}` : "";
			const $move = $(`<div class="fm-move">
				<div class="fm-move-text"><strong>${__("Moving files from {0} to {1}", names)}</strong>
					<div class="fm-muted">${__("{0} of {1}", [done, move.total])}${failed}</div></div>
				<div class="fm-bar" role="progressbar" aria-valuenow="${percent}" aria-valuemin="0" aria-valuemax="100">
					<span style="width: ${percent}%"></span></div>
			</div>`);
			return $move.append(
				frappe.ui.button({
					label: move.status === "Stopping" ? __("Stopping...") : __("Stop"),
					variant: "outline",
					disabled: move.status === "Stopping",
					onclick: () => frappe.xcall(`${API}.stop_move`, { name: move.name }, "POST"),
				})
			);
		})
	);
}

// The storage that takes the new files is the most likely home for the old ones.
function get_main_storage(storages) {
	const enabled = storages.filter((storage) => storage.enabled);
	return (enabled.find((storage) => storage.folders.includes("Home")) || enabled[0]).name;
}
