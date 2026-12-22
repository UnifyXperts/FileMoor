// The Bucket Files page: what is really in the bucket, and which File uses each object.

import { escape, format_size } from "./parts.js";
import { open_unused_files } from "./unused_files.js";

const METHOD = "filemoor.filemoor.page.filemoor_bucket.filemoor_bucket.get_objects";

export class BucketPage {
	constructor(page) {
		this.page = page;
		this.folder = "";
		this.$body = $(`<div class="fm-page">
			<div class="fm-toolbar"><div class="fm-pick"></div><div class="fm-tabs"></div></div>
			<div class="fm-message"></div>
			<div class="fm-table-wrap hidden"><table class="fm-table">
				<thead><tr><th>${__("File")}</th><th>${__("Attached To")}</th>
				<th class="fm-number">${__("Size")}</th><th class="fm-number">${__("Modified")}</th></tr></thead>
				<tbody></tbody></table></div>
			<div class="fm-more hidden"></div>
		</div>`).appendTo(page.main);
		this.storage = frappe.ui.form.make_control({
			parent: this.$body.find(".fm-pick"),
			df: {
				fieldtype: "Link",
				fieldname: "storage",
				options: "FileMoor Storage",
				placeholder: __("Storage"),
				change: () => this.reload(),
			},
			only_input: true,
			render_input: true,
		});
		this.$body.find(".fm-tabs").append(
			frappe.ui.tab_buttons({
				label: __("Folder"),
				options: [
					{ label: __("All"), value: "" },
					{ label: __("Private"), value: "private" },
					{ label: __("Public"), value: "public" },
				],
				value: "",
				on_change: (folder) => {
					this.folder = folder;
					this.reload(true);
				},
			})
		);
		this.$body.find(".fm-more").append(
			frappe.ui.button({
				label: __("Load More"),
				variant: "outline",
				onclick: () => this.load(),
			})
		);
		page.set_secondary_action(__("All Storages"), () => frappe.set_route("filemoor-setup"));
		page.add_inner_button(__("Find Unused Files"), () => {
			const storage = this.storage.get_value();
			if (storage) open_unused_files(storage, () => this.reload(true));
		});
	}

	async show(name) {
		if (!name && !this.storage.get_value()) {
			const [first] = await frappe.db.get_list("FileMoor Storage", { limit: 1 });
			name = first?.name;
		}
		if (name) await this.storage.set_value(name);
		this.reload(true);
	}

	reload(force = false) {
		const storage = this.storage.get_value();
		if (!force && storage === this.current) return;
		this.current = storage;
		this.request = {}; // an answer to an older request is ignored
		this.last_key = null;
		this.$body.find("tbody").empty();
		this.$body.find(".fm-table-wrap, .fm-more").addClass("hidden");
		if (!storage) return this.show_message(__("Select a storage to see its files."));
		this.show_message(__("Loading..."));
		return this.load();
	}

	async load() {
		const request = this.request;
		let page;
		try {
			page = await frappe.xcall(
				METHOD,
				{ storage: this.current, folder: this.folder, start_after: this.last_key },
				"GET"
			);
		} catch (error) {
			if (request === this.request) this.show_message(__("Could not read the bucket."));
			return;
		}
		if (request !== this.request) return;
		if (!page.objects.length && !this.last_key) return this.show_message(__("No files here."));
		this.show_message("");
		this.last_key = page.objects.at(-1)?.key;
		this.$body
			.find("tbody")
			.append(page.objects.map((object) => this.get_row(object)).join(""));
		this.$body.find(".fm-table-wrap").removeClass("hidden");
		this.$body.find(".fm-more").toggleClass("hidden", !page.has_more);
	}

	get_row({ key, file, size, last_modified }) {
		const name = file
			? `<a href="/desk/file/${encodeURIComponent(file.name)}">${escape(file.file_name)}</a>`
			: `${escape(key.split("/").pop())} ${frappe.ui.badge.html({
					label: key.includes("backups/") ? __("Backup") : __("Not on This Site"),
					theme: key.includes("backups/") ? "gray" : "orange",
					size: "sm",
			  })}`;
		const attached = file?.attached_to_name
			? `<a href="${frappe.utils.get_form_link(
					file.attached_to_doctype,
					file.attached_to_name
			  )}">${escape(file.attached_to_name)}</a>
				<div class="fm-muted">${escape(__(file.attached_to_doctype))}</div>`
			: "";
		const modified = last_modified
			? moment.utc(last_modified).local().format("YYYY-MM-DD HH:mm")
			: "";
		return `<tr><td>${name}<div class="fm-muted">${escape(key)}</div></td><td>${attached}</td>
			<td class="fm-number">${format_size(size)}</td><td class="fm-number">${modified}</td></tr>`;
	}

	show_message(message) {
		this.$body.find(".fm-message").text(message).toggleClass("hidden", !message);
	}
}
