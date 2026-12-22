// The steps of the wizard. Each one draws itself into $body and puts its controls in wizard.fields.
//   saves: write the storage when the user continues

import { call, escape, make_field, make_sides, render_choices, render_guide } from "./parts.js";
import { describe_automation, render_automation } from "./automation_step.js";
import { render_files, render_links } from "./file_steps.js";
import { AWS_REGIONS, PLACE, PROVIDERS, get_access_guide, get_bucket_guide } from "./providers.js";

export const STEPS = [
	{
		key: "provider",
		label: __("Provider"),
		title: __("Where do you want to keep the files?"),
		intro: __("Choose the service that has your bucket, or that you want to make one with."),
		render: render_provider,
	},
	{
		key: "bucket",
		label: __("Bucket"),
		title: __("Create the bucket"),
		intro: __("If you have a private bucket already, enter it here and continue."),
		render: render_bucket,
	},
	{
		key: "access",
		label: __("Access"),
		title: __("Give this site access"),
		intro: __(
			"Make a key that works for this bucket only. Continue tests it with a small file."
		),
		next: __("Check and Continue"),
		saves: true,
		render: render_access,
	},
	{
		key: "files",
		label: __("Files"),
		title: __("Which files go to this storage?"),
		intro: __("This applies to new files. Files that are on this server now stay there."),
		saves: true,
		render: render_files,
		validate: (wizard) =>
			wizard.scope === "some" && !wizard.values.folders.length
				? __("Select a folder.")
				: null,
	},
	{
		key: "links",
		label: __("Links"),
		title: __("How do people open the files?"),
		intro: __("Keep the first option of each if you are not sure. You can change this later."),
		saves: true,
		render: render_links,
		validate: ({ public_mode, values }) =>
			public_mode !== "site" && !values.public_base_url
				? __("Enter the address of the CDN.")
				: null,
	},
	{
		key: "automation",
		label: __("Automation"),
		title: __("What can FileMoor do on its own?"),
		intro: __("All of this is optional. You can change it later."),
		saves: true,
		render: render_automation,
	},
	{
		key: "review",
		label: __("Review"),
		title: __("Review the storage"),
		intro: __("At the end, FileMoor tests the storage once more and turns it on."),
		next: __("Turn On"),
		saves: true,
		render: render_review,
	},
];

function render_provider(wizard, $body) {
	const { values, data } = wizard;
	if (data.has_files) add_lock_note($body);
	render_choices($body, {
		label: __("Provider"),
		value: values.provider,
		options: PROVIDERS.map((option) => ({
			...option,
			disabled: data.has_files && option.value !== values.provider,
		})),
		on_change: (provider) => {
			if (provider === values.provider) return;
			Object.assign(values, { provider, endpoint: "", public_base_url: "", secure: 1 });
			values.region = { "Amazon S3": "", "Cloudflare R2": "auto" }[provider] ?? "us-east-1";
		},
	}).addClass("fm-choices-grid");
}

function add_lock_note($body) {
	$body.append(
		frappe.ui.alert({
			title: __(
				"This storage holds files, so its location is locked. To use another bucket, add a new storage."
			),
			theme: "blue",
		})
	);
}

function render_bucket(wizard, $body) {
	const { values, data, fields } = wizard;
	const locked = data.has_files ? 1 : 0;
	const is_aws = values.provider === "Amazon S3";
	if (locked) add_lock_note($body);
	const [$there, $here] = make_sides($body);
	const draw_guide = () =>
		render_guide($there, PLACE[values.provider], get_bucket_guide(values));

	if (is_aws) {
		fields.region = make_field(
			$here,
			{
				fieldtype: "Autocomplete",
				fieldname: "region",
				label: __("Region"),
				options: AWS_REGIONS,
				reqd: 1,
				read_only: locked,
				description: __("The region that the bucket is in."),
				change: () => {
					values.region = fields.region?.get_value();
					draw_guide();
				},
			},
			values.region === "auto" ? "" : values.region
		);
	} else {
		fields.endpoint = make_field(
			$here,
			{
				fieldtype: "Data",
				fieldname: "endpoint",
				label: __("Endpoint"),
				reqd: 1,
				read_only: locked,
				placeholder:
					values.provider === "Cloudflare R2"
						? "<account id>.r2.cloudflarestorage.com"
						: "minio.example.com:9000",
			},
			values.endpoint
		);
		if (values.provider !== "Cloudflare R2") {
			fields.region = make_field(
				$here,
				{
					fieldtype: "Data",
					fieldname: "region",
					label: __("Region"),
					reqd: 1,
					read_only: locked,
				},
				values.region
			);
			fields.secure = make_field(
				$here,
				{
					fieldtype: "Check",
					fieldname: "secure",
					label: __("Use HTTPS"),
					read_only: locked,
				},
				values.secure
			);
		}
	}
	fields.bucket_name = make_field(
		$here,
		{
			fieldtype: "Data",
			fieldname: "bucket_name",
			label: __("Bucket name"),
			reqd: 1,
			read_only: locked,
		},
		values.bucket_name
	);
	fields.key_prefix = make_field(
		$here,
		{
			fieldtype: "Data",
			fieldname: "key_prefix",
			label: __("Folder in the bucket"),
			description: __("Optional. Use it if other systems share this bucket."),
		},
		values.key_prefix
	);
	fields.title = make_field(
		$here,
		{
			fieldtype: "Data",
			fieldname: "title",
			label: __("Name of this storage"),
			description: __("What people see on this site. If empty, it is the bucket name."),
		},
		wizard.name || values.title
	);
	fields.title.get_value = () =>
		fields.title.get_input_value().trim() || fields.bucket_name.get_value();
	draw_guide();
}

async function render_access(wizard, $body) {
	const { values, data, fields } = wizard;
	const [$there, $here] = make_sides($body);
	fields.access_key = make_field(
		$here,
		{ fieldtype: "Data", fieldname: "access_key", label: __("Access key"), reqd: 1 },
		values.access_key
	);
	fields.secret_key = make_field(
		$here,
		{
			fieldtype: "Password",
			fieldname: "secret_key",
			label: __("Secret access key"),
			no_password_check: 1,
			reqd: data.has_secret ? 0 : 1,
			description: data.has_secret
				? __("A key is stored. Leave this empty to keep it.")
				: __("Stored encrypted. This page never shows it again."),
		},
		values.secret_key
	);
	fields.secret_key.$input?.attr("autocomplete", "new-password");
	const { policies } = await call("get_policies", { values });
	render_guide($there, PLACE[values.provider], get_access_guide(values, policies));
}

function render_review(wizard, $body) {
	const { values, data } = wizard;
	const scope = {
		all: __("All new files"),
		some: values.folders.join(", "),
		pick: __("Only files that you pick"),
	}[wizard.get_scope()];
	const rows = [
		[
			"bucket",
			__("Bucket"),
			[
				values.provider,
				[values.bucket_name, values.key_prefix].filter(Boolean).join("/"),
				values.region,
			].join(" · "),
		],
		["access", __("Access key"), values.access_key],
		["files", __("Takes"), scope],
		["files", __("Stays on this server"), values.ignored_doctypes.join(", ") || __("Nothing")],
		["links", __("Private files open"), describe_opening(values)],
		["links", __("Public files open"), values.public_base_url || __("Through this site")],
		["automation", __("Automation"), describe_automation(values)],
	];
	$body.html(
		`<dl class="fm-summary">${rows
			.map(
				([step, label, value]) => `<div><dt>${label}</dt><dd>${escape(value)}</dd>
			<button type="button" class="fm-edit" data-step="${step}" aria-label="${__("Change {0}", [
					label,
				])}">${__("Change")}</button></div>`
			)
			.join("")}</dl>`
	);
	$body.find(".fm-edit").on("click", (event) => {
		wizard.show_step(STEPS.findIndex((step) => step.key === event.currentTarget.dataset.step));
	});
	if (!wizard.is_new && data.enabled) wizard.set_next_label(__("Check and Finish"));
}

function describe_opening({ use_presigned_urls, presigned_mimetypes }) {
	if (!use_presigned_urls) return __("Through this site");
	const types = presigned_mimetypes.trim().split("\n").filter(Boolean).join(", ");
	return types
		? __("Through this site, but with temporary links for {0}", [types])
		: __("With temporary links");
}
