// The step with the jobs that FileMoor can do on its own. All are off until someone turns them on.

import { call, escape, make_field, render_guide } from "./parts.js";
import { PLACE, get_cors_guide } from "./providers.js";

export function render_automation(wizard, $body) {
	const { values, data } = wizard;
	const has_other = Boolean(data.other_storages.length);
	const options = [
		{
			label: __("Check this storage every day"),
			text: __(
				"Alerts every System Manager if a key stops working or private files become public."
			),
			is_on: values.daily_check,
			toggle: (on) => (values.daily_check = on),
		},
		{
			label: __("Back up this site to the bucket"),
			text: __(
				"The database and the site config. Anyone who can read the bucket can read them."
			),
			is_on: Boolean(values.backup_frequency),
			toggle: (on) => (values.backup_frequency = on ? "Daily" : ""),
			fields: [
				{
					fieldtype: "Select",
					fieldname: "backup_frequency",
					label: __("How often"),
					options: ["Daily", "Weekly"],
				},
				{
					fieldtype: "Int",
					fieldname: "backups_to_keep",
					label: __("Backups to keep"),
					reqd: 1,
				},
				{
					fieldtype: "Check",
					fieldname: "backup_files",
					label: __("Include the files on this server"),
					description: __("Files that are in a storage are not part of a backup."),
				},
			],
		},
		{
			label: __("Archive old files"),
			text: has_other
				? __(
						"Moves files to another storage when they reach an age, for example one that costs less."
				  )
				: __("Needs a second storage. Add one, then come back here."),
			is_on: Boolean(values.archive_after_days),
			disabled: !has_other,
			toggle: (on) => {
				values.archive_after_days = on ? 365 : 0;
				if (!on) values.archive_storage = "";
			},
			fields: [
				{
					fieldtype: "Int",
					fieldname: "archive_after_days",
					label: __("Age in days"),
					reqd: 1,
				},
				{
					fieldtype: "Select",
					fieldname: "archive_storage",
					label: __("Move them to"),
					options: ["", ...data.other_storages],
					reqd: 1,
				},
			],
		},
		{
			label: __("Upload large files straight to the bucket"),
			text: __(
				"Adds Large File to the upload dialog of desk users. These files are private, and do not load this server."
			),
			is_on: values.direct_uploads,
			toggle: (on) => (values.direct_uploads = on),
			fields: [
				{
					fieldtype: "Int",
					fieldname: "direct_upload_limit",
					label: __("Largest file in MB"),
					reqd: 1,
				},
			],
			render_more: ($parent) => render_cors_guide(wizard, $parent),
		},
	];
	const $options = $('<div class="fm-options"></div>').appendTo($body);
	options.forEach((option) => render_option(wizard, option).appendTo($options));

	wizard.fields.alert_emails = make_field(
		$("<div class='fm-gap'>").appendTo($body),
		{
			fieldtype: "Small Text",
			fieldname: "alert_emails",
			label: __("Also email alerts to"),
			description: __(
				"Optional. One address per line. Used for failed checks and failed backups."
			),
		},
		values.alert_emails
	);
}

export function describe_automation(values) {
	const parts = [
		values.daily_check && __("Daily check"),
		values.backup_frequency &&
			(values.backup_frequency === "Daily" ? __("Daily backup") : __("Weekly backup")),
		values.archive_after_days &&
			__("Archive to {0} after {1} days", [
				values.archive_storage,
				values.archive_after_days,
			]),
		values.direct_uploads && __("Large uploads"),
	];
	return parts.filter(Boolean).join(", ") || __("Nothing");
}

function render_option(wizard, option) {
	const $option = $(`<div class="fm-option">
		<div class="fm-option-switch"></div><div class="fm-option-fields"></div>
	</div>`);
	const $fields = $option.find(".fm-option-fields");
	const show_fields = (is_on) => {
		$fields.empty();
		(option.fields || []).forEach((df) => {
			delete wizard.fields[df.fieldname];
			if (is_on) {
				wizard.fields[df.fieldname] = make_field($fields, df, wizard.values[df.fieldname]);
			}
		});
		if (is_on) option.render_more?.($('<div class="fm-option-more"></div>').appendTo($fields));
	};
	const control = make_field(
		$option.find(".fm-option-switch"),
		{
			fieldtype: "Switch",
			label: option.label,
			description: option.text,
			read_only: option.disabled && !option.is_on ? 1 : 0,
		},
		option.is_on ? 1 : 0
	);
	control.$input?.on("change", () => {
		const is_on = control.$input.prop("checked") ? 1 : 0;
		option.toggle(is_on);
		show_fields(is_on);
	});
	show_fields(option.is_on);
	return $option;
}

async function render_cors_guide({ values }, $parent) {
	const { cors } = await call("get_policies", { values });
	render_guide($parent, escape(PLACE[values.provider]), get_cors_guide(values, cors));
}
