// The FileMoor Setup page. A site without a storage starts with a welcome. After that, the page lists the
// storages, and the wizard adds or changes one. The route holds the open storage: filemoor-setup/<name>.

import { call, escape, format_size, get_status_badge, render_checks } from "./parts.js";
import { open_backups } from "./backups.js";
import { open_move_dialog, watch_moves } from "./move_files.js";
import { SetupWizard } from "./wizard.js";

const ROUTE = "filemoor-setup";

export class SetupPage {
	constructor(page) {
		this.page = page;
		this.$body = $('<div class="fm-page"></div>').appendTo(page.main);
	}

	async show(name) {
		this.page.clear_actions();
		this.page.clear_secondary_action();
		this.page.set_title(__("FileMoor"));
		this.show_loading();
		if (name) {
			const storage = name === "new" ? null : name;
			const data = await call("get_storage_values", { name: storage }, "GET");
			this.wizard = new SetupWizard(this, storage, data);
			return;
		}
		const overview = await call("get_overview", {}, "GET");
		if (overview.storages.length) this.render_list(overview);
		else this.render_welcome();
	}

	open(name) {
		if (frappe.get_route()[1] === name) this.show(name);
		else frappe.set_route(...[ROUTE, name].filter(Boolean));
	}

	show_loading() {
		const line = frappe.ui.skeleton.html({ width: "100%", height: "96px" });
		this.$body.html(`<div class="fm-loading" aria-busy="true">${line}${line}</div>`);
	}

	render_welcome() {
		const points = [
			[
				"shield-check",
				__("Private files stay private"),
				__("People open them with the same access rights as before."),
			],
			[
				"folder-input",
				__("You choose what moves"),
				__("All new files, some folders, or only the files that you pick."),
			],
			[
				"undo-2",
				__("You can go back"),
				__("Clear the storage of a file, and it returns to this server."),
			],
		];
		this.$body.html(`<section class="fm-welcome">
			<h2>${__("Keep your files in your own bucket")}</h2>
			<p>${__(
				"FileMoor stores the files of this site in Amazon S3, Cloudflare R2, MinIO or a similar service."
			)}</p>
			<ul class="fm-points">${points
				.map(
					([icon, title, text]) => `<li>${frappe.utils.icon(icon, "md")}
					<div><strong>${title}</strong><span>${text}</span></div></li>`
				)
				.join("")}</ul>
			<div class="fm-start"></div>
			<p class="fm-note">${__(
				"For Amazon S3 you need an AWS login that can create a bucket and an IAM user. The setup shows each step."
			)}</p>
		</section>`);
		this.$body.find(".fm-start").append(
			frappe.ui.button({
				label: __("Set Up a Storage"),
				variant: "solid",
				size: "md",
				onclick: () => this.open("new"),
			})
		);
	}

	render_list({ storages, moves }) {
		this.page.set_primary_action(__("Add Storage"), () => this.open("new"), "plus");
		this.$body.html('<div class="fm-moves"></div><div class="fm-list"></div>');
		if (storages.some((storage) => storage.enabled)) {
			this.page.set_secondary_action(__("Move Files"), () =>
				open_move_dialog(storages, () => this.show())
			);
		}
		watch_moves(this.$body.find(".fm-moves"), moves, () => this.show());
		storages.forEach((storage) =>
			this.render_card(storage).appendTo(this.$body.find(".fm-list"))
		);
	}

	render_card(storage) {
		const folders = storage.folders.includes("Home")
			? [__("All new files"), ...storage.folders.filter((folder) => folder !== "Home")]
			: storage.folders;
		const place = [storage.bucket_name, storage.key_prefix].filter(Boolean).join("/");
		const $card = $(`<article class="fm-card">
			<header>
				<div>
					<h3>${escape(storage.name)}</h3>
					<div class="fm-muted">${[storage.provider, place, storage.region].map(escape).join(" · ")}</div>
				</div>
				${get_status_badge(storage)}
			</header>
			<dl>
				<div><dt>${__("Files")}</dt><dd>${escape(storage.files)}</dd></div>
				<div><dt>${__("Size")}</dt><dd>${format_size(storage.size)}</dd></div>
				<div><dt>${__("Takes")}</dt><dd>${
			folders.map(escape).join(", ") || __("Files that you pick")
		}</dd></div>
				<div><dt>${__("Last check")}</dt><dd class="fm-last-check">${this.get_last_check(
			storage
		)}</dd></div>
				${this.get_backup_line(storage)}
			</dl>
			<div class="fm-card-checks"></div>
			<footer></footer>
		</article>`);
		$card.find("footer").append(this.get_card_buttons(storage, $card));
		return $card;
	}

	get_backup_line({ backup_frequency, last_backup, last_backup_on }) {
		if (!backup_frequency && !last_backup) return "";
		const color = last_backup === "Failed" ? "text-danger" : "text-success";
		const status = { Done: __("Done"), Failed: __("Failed") }[last_backup];
		const text = status
			? `<span class="${color}">${status}</span> ${frappe.datetime.comment_when(
					last_backup_on
			  )}`
			: __("Not yet");
		return `<div><dt>${__("Last backup")}</dt><dd>${text}</dd></div>`;
	}

	get_last_check({ last_check, last_checked_on }) {
		if (!last_check) return __("Never");
		const label = last_check === "Passed" ? __("Passed") : __("Failed");
		const color = last_check === "Passed" ? "text-success" : "text-danger";
		return `<span class="${color}">${label}</span> ${frappe.datetime.comment_when(
			last_checked_on
		)}`;
	}

	get_card_buttons(storage, $card) {
		const { name, setup_complete, enabled } = storage;
		if (!setup_complete) {
			return [
				frappe.ui.button({
					label: __("Continue Setup"),
					variant: "solid",
					onclick: () => this.open(name),
				}),
				frappe.ui.button({
					label: __("Remove"),
					variant: "ghost",
					theme: "red",
					onclick: () => this.remove(name),
				}),
			];
		}
		return [
			frappe.ui.button({ label: __("Configure"), onclick: () => this.open(name) }),
			frappe.ui.button({
				label: __("Browse Files"),
				variant: "ghost",
				onclick: () => frappe.set_route("filemoor-bucket", name),
			}),
			frappe.ui.button({
				label: __("Check"),
				variant: "ghost",
				onclick: () => this.check(name, $card),
			}),
			...(storage.backup_frequency || storage.last_backup
				? [
						frappe.ui.button({
							label: __("Backups"),
							variant: "ghost",
							onclick: () => open_backups(name),
						}),
				  ]
				: []),
			frappe.ui.button({
				label: __("All Settings"),
				variant: "ghost",
				onclick: () => frappe.set_route("Form", "FileMoor Storage", name),
			}),
			frappe.ui.button({
				label: enabled ? __("Turn Off") : __("Turn On"),
				variant: "ghost",
				css_class: "fm-push",
				onclick: () => this.toggle(name, !enabled),
			}),
		];
	}

	async check(name, $card) {
		const { passed, results } = await call("check_storage", { name });
		render_checks($card.find(".fm-card-checks"), results);
		$card.find(".fm-last-check").html(
			this.get_last_check({
				last_check: passed ? "Passed" : "Failed",
				last_checked_on: frappe.datetime.now_datetime(),
			})
		);
	}

	toggle(name, enable) {
		const save = () =>
			call("set_enabled", { name, enabled: enable ? 1 : 0 }).then(() => this.show());
		if (enable) return save();
		frappe.confirm(
			__(
				"Turn off {0}? Its files still open. New files stay on this server, and nobody can move or delete the files in the bucket.",
				[escape(name).bold()]
			),
			save
		);
	}

	remove(name) {
		frappe.confirm(__("Remove {0}? The bucket does not change.", [escape(name).bold()]), () =>
			frappe
				.xcall("frappe.client.delete", { doctype: "FileMoor Storage", name })
				.then(() => this.show())
		);
	}
}
