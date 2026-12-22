// The two steps about files: which ones go to the storage, and how people open them.

import { call, escape, make_field, make_sides, render_choices, render_guide } from "./parts.js";
import { PLACE, get_cdn_guide, get_public_guide } from "./providers.js";

const MEDIA_TYPES = "video/\naudio/";

export function render_files(wizard, $body) {
	const { values, data, fields } = wizard;
	const owner_of_home = data.taken_folders.Home;
	wizard.scope = wizard.get_scope();
	if (!wizard.scope_was_shown && wizard.is_new && !values.folders.length && !owner_of_home) {
		wizard.scope = "all";
		values.folders = ["Home"];
	}
	wizard.scope_was_shown = true;

	const $folders = $("<div>");
	const show_folders = () => {
		$folders.empty();
		delete fields.folders;
		if (wizard.scope !== "some") return;
		fields.folders = make_field(
			$folders,
			{
				fieldtype: "MultiSelectPills",
				fieldname: "folders",
				label: __("Folders"),
				get_data: () =>
					data.folders
						.filter((folder) => folder !== "Home" && !data.taken_folders[folder])
						.map((folder) => ({ value: folder, description: "" })),
				description: __(
					"Files attached to documents are in Home/Attachments. Subfolders are not included."
				),
			},
			values.folders
		);
	};
	render_choices($body, {
		label: __("Files"),
		value: wizard.scope,
		options: [
			{
				value: "all",
				label: __("All new files"),
				text: owner_of_home
					? __("{0} takes all new files already.", [owner_of_home])
					: __("Every upload and attachment, unless its folder has another storage."),
				disabled: Boolean(owner_of_home),
			},
			{
				value: "some",
				label: __("Only some folders"),
				text: __("You choose the folders of the File Manager."),
			},
			{
				value: "pick",
				label: __("Only files that I pick"),
				text: __("You select this storage on a file to move it."),
			},
		],
		on_change: (scope) => {
			wizard.scope = scope;
			values.folders = scope === "all" ? ["Home"] : [];
			show_folders();
		},
	});
	$body.append($folders);
	show_folders();

	fields.ignored_doctypes = make_field(
		$("<div class='fm-gap'>").appendTo($body),
		{
			fieldtype: "MultiSelectPills",
			fieldname: "ignored_doctypes",
			label: __("Keep files of these DocTypes on this server"),
			get_data: (text) => frappe.db.get_link_options("DocType", text),
			description: __(
				"The system makes and deletes files for these often, so they are faster here."
			),
		},
		values.ignored_doctypes
	);
}

export function render_links(wizard, $body) {
	const { values } = wizard;
	const opening = !values.use_presigned_urls
		? "site"
		: { "": "all", [MEDIA_TYPES]: "media" }[values.presigned_mimetypes.trim()] || "custom";
	const options = [
		{
			value: "site",
			label: __("Through this site"),
			text: __("Access is checked each time a file opens. The bucket stays hidden."),
		},
		{
			value: "media",
			label: __("Temporary links for video and audio"),
			text: __(
				"The browser streams media without loading this server. Other files go through this site."
			),
		},
		{
			value: "all",
			label: __("Temporary links for all files"),
			text: __(
				"Least work for this server. Until it expires, anyone who gets a link can open the file."
			),
		},
	];
	if (opening === "custom") {
		options.push({
			value: "custom",
			label: __("As set on the form"),
			text: values.presigned_mimetypes,
		});
	}
	$body.append(
		`<h4 class="fm-side-title">${__(
			"Private files, and public files that go through this site"
		)}</h4>`
	);
	render_choices($body, {
		label: __("How files open"),
		value: opening,
		options,
		on_change: (choice) => {
			values.use_presigned_urls = choice === "site" ? 0 : 1;
			if (choice === "media") values.presigned_mimetypes = MEDIA_TYPES;
			if (choice === "all") values.presigned_mimetypes = "";
		},
	});
	render_public_links(wizard, $body);
}

async function render_public_links(wizard, $body) {
	const { values, fields } = wizard;
	$body.append(
		`<h4 class="fm-side-title fm-gap">${__("Public files, such as website images")}</h4>`
	);
	const $choices = $("<div>").appendTo($body);
	const $details = $("<div>").appendTo($body);
	const { policies, direct_url } = await call("get_policies", { values });
	const is_r2 = values.provider === "Cloudflare R2";
	const modes = { "": "site", [direct_url]: "direct" };
	wizard.public_mode = modes[values.public_base_url || ""] || "cdn";

	const show_details = () => {
		$details.empty();
		delete fields.public_base_url;
		if (wizard.public_mode === "site") return;
		const [$there, $here] = make_sides($details);
		if (wizard.public_mode === "direct") {
			render_guide($there, PLACE[values.provider], get_public_guide(values, policies));
			$here.append(`<p>${__("Public files get this address:")}</p>
				<div class="fm-address">${escape(direct_url)}</div>
				<p class="fm-note">${__(
					"Continue checks that public files open, and that private files do not."
				)}</p>`);
			return;
		}
		render_guide($there, PLACE[values.provider], get_cdn_guide(values, policies));
		fields.public_base_url = make_field(
			$here,
			{
				fieldtype: "Data",
				fieldname: "public_base_url",
				label: __("Address of the CDN"),
				reqd: 1,
				placeholder: "https://files.example.com",
				description: __(
					"Continue checks that public files open, and that private files do not."
				),
			},
			values.public_base_url
		);
	};
	render_choices($choices, {
		label: __("Public files"),
		value: wizard.public_mode,
		options: [
			{
				value: "site",
				label: __("Through this site"),
				text: __("Nothing to do at the provider. The bucket stays fully private."),
			},
			{
				value: "direct",
				label: __("Straight from the bucket"),
				text: is_r2
					? __("Not safe with R2. It would make the private files public too.")
					: __(
							"Fast for a busy website. The public folder of the bucket becomes readable for everyone."
					  ),
				disabled: is_r2,
			},
			{
				value: "cdn",
				label: __("Through a CDN"),
				text: is_r2
					? __("Not safe with R2. It would make the private files public too.")
					: __("Fastest for visitors far away, for example with CloudFront."),
				disabled: is_r2,
			},
		],
		on_change: (mode) => {
			wizard.public_mode = mode;
			values.public_base_url = mode === "direct" ? direct_url : "";
			show_details();
		},
	});
	show_details();
}
