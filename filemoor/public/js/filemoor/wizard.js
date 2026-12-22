// Walks through one storage. A step saves when the user continues, so an unfinished setup can go on later.
// A new storage stays off until the last step, where every check must pass.

import { call, escape, render_checks } from "./parts.js";
import { STEPS } from "./steps.js";

// A change in one of these can break the storage, so it is saved only after the checks pass.
const CHECKED_FIELDS = [
	"provider",
	"endpoint",
	"secure",
	"region",
	"bucket_name",
	"key_prefix",
	"access_key",
	"secret_key",
	"public_base_url",
	"direct_uploads",
];

export class SetupWizard {
	constructor(setup, name, data) {
		this.setup = setup;
		this.page = setup.page;
		this.name = name;
		this.data = data;
		this.values = data.values;
		this.fields = {};
		this.is_new = !data.setup_complete || !name;
		this.values.secret_key = "";
		this.values.title = name || "";
		this.remember_saved();

		this.page.set_title(name || __("New Storage"));
		this.page.clear_actions();
		this.page.set_secondary_action(__("All Storages"), () => this.leave());
		this.make_layout();
		// A saved draft has a bucket and keys that work
		this.reached = name ? STEPS.length - 1 : 0;
		const first_step = name ? (this.is_new ? "files" : "review") : "provider";
		this.show_step(STEPS.findIndex((step) => step.key === first_step));
	}

	make_layout() {
		this.setup.$body.html(`<div class="fm-wizard">
			<nav class="fm-rail" aria-label="${__("Setup steps")}"></nav>
			<section class="fm-step">
				<header><div class="fm-count"></div><h2></h2><p></p></header>
				<div class="fm-step-body"></div>
				<div class="fm-step-checks" aria-live="polite"></div>
				<footer></footer>
			</section>
		</div>`);
		this.$rail = this.setup.$body.find(".fm-rail");
		this.$step = this.setup.$body.find(".fm-step");
		this.$checks = this.$step.find(".fm-step-checks");
		this.$back = frappe.ui.button({
			label: __("Back"),
			variant: "outline",
			onclick: () => this.go_to(this.index - 1),
		});
		this.$next = frappe.ui.button({
			label: __("Continue"),
			variant: "solid",
			onclick: () => this.next(),
		});
		this.$step.children("footer").append(this.$back, this.$next);
	}

	show_step(index) {
		this.index = index;
		this.reached = Math.max(this.reached, index);
		this.step = STEPS[index];
		this.fields = {};
		this.$checks.empty();
		this.$step.find(".fm-count").text(__("Step {0} of {1}", [index + 1, STEPS.length]));
		this.$step.find("header h2").text(this.step.title);
		this.$step.find("header p").text(this.step.intro);
		this.$back.toggle(index > 0);
		this.set_next_label(this.step.next || __("Continue"));
		this.render_rail();
		this.step.render(this, this.$step.find(".fm-step-body").empty());
		this.setup.$body[0].scrollIntoView({ block: "start" });
	}

	set_next_label(label) {
		this.$next.find(".es-button__label").text(label);
	}

	render_rail() {
		this.$rail.empty();
		STEPS.forEach((step, index) => {
			const state =
				index === this.index ? "current" : index < this.reached ? "done" : "todo";
			const mark = state === "done" ? frappe.utils.icon("check", "xs") : index + 1;
			$(
				`<button type="button" class="${state}"><span>${mark}</span>${escape(
					step.label
				)}</button>`
			)
				.prop("disabled", index > this.reached)
				.attr("aria-current", index === this.index ? "step" : null)
				.on("click", () => this.go_to(index))
				.appendTo(this.$rail);
		});
	}

	// Going back needs no save. Going forward goes through Continue, so nothing is skipped.
	async go_to(index) {
		if (index > this.index && !(await this.save_step())) return;
		this.collect();
		this.show_step(index);
	}

	async next() {
		if (!(await this.save_step())) return;
		if (this.step.key === "review") return this.finish();
		this.show_step(this.index + 1);
	}

	collect() {
		Object.entries(this.fields).forEach(([name, field]) => {
			this.values[name] = field.get_value();
		});
	}

	// True if the step is complete, checked if needed, and saved.
	async save_step() {
		this.collect();
		const missing = Object.values(this.fields).filter(
			(field) => field.df.reqd && !field.get_value()
		);
		if (missing.length) {
			frappe.show_alert({
				message: __("Enter {0}.", [missing.map((field) => field.df.label).join(", ")]),
				indicator: "orange",
			});
			missing[0].set_focus();
			return false;
		}
		const problem = this.step.validate?.(this);
		if (problem) {
			frappe.show_alert({ message: problem, indicator: "orange" });
			return false;
		}
		if (!this.step.saves || (this.name && this.saved === this.get_state())) return true;
		if (this.saved_connection !== this.get_state(CHECKED_FIELDS) && !(await this.check())) {
			return false;
		}
		await this.save();
		return true;
	}

	async check() {
		this.$checks.html(`<div class="fm-muted">${__("Checking with a test file...")}</div>`);
		try {
			const { passed, results } = await call("check_storage", {
				values: this.values,
				name: this.name,
			});
			this.show_checks(results);
			return passed;
		} catch (error) {
			this.$checks.empty(); // Frappe already shows the message
			return false;
		}
	}

	show_checks(results) {
		render_checks(this.$checks, results);
		this.$checks[0].scrollIntoView({ block: "nearest" });
	}

	async save() {
		this.name = await call("save_storage", { values: this.values, name: this.name });
		this.data.has_secret = true;
		this.values.secret_key = "";
		this.values.title = this.name;
		this.remember_saved();
		this.page.set_title(this.name);
		// A reload of the page must open this storage, also after a new name
		window.history.replaceState(
			null,
			"",
			frappe.router.make_url(["filemoor-setup", this.name])
		);
	}

	remember_saved() {
		this.saved = this.get_state();
		this.saved_connection = this.name ? this.get_state(CHECKED_FIELDS) : null;
	}

	get_state(fields = Object.keys(this.values).sort()) {
		return JSON.stringify(fields.map((field) => this.values[field] || ""));
	}

	async finish() {
		this.$checks.html(`<div class="fm-muted">${__("Checking with a test file...")}</div>`);
		const { passed, results } = await call("finish_setup", { name: this.name });
		this.show_checks(results);
		if (passed) this.show_done();
	}

	show_done() {
		this.page.clear_actions();
		const takes = {
			all: __("New files on this site now go to the bucket."),
			some: __("New files in the folders that you chose now go to the bucket."),
			pick: __("Open a file in the File Manager and select this storage to move it."),
		}[this.get_scope()];
		this.setup.$body.html(`<section class="fm-welcome fm-done">
			<span class="fm-done-icon">${frappe.utils.icon("circle-check", "xl")}</span>
			<h2>${__("{0} is on", [escape(this.name)])}</h2>
			<p>${takes}</p>
			<p>${__(
				"Files that were on this server before stay there. To move one, open it and select a storage."
			)}</p>
			<div class="fm-start"></div>
		</section>`);
		this.setup.$body.find(".fm-start").append(
			frappe.ui.button({
				label: __("Open File Manager"),
				variant: "solid",
				size: "md",
				onclick: () => frappe.set_route("List", "File", "Home"),
			}),
			frappe.ui.button({
				label: __("All Storages"),
				size: "md",
				onclick: () => this.setup.open(),
			})
		);
	}

	get_scope() {
		if (this.values.folders.includes("Home")) return "all";
		return this.values.folders.length ? "some" : "pick";
	}

	leave() {
		this.collect();
		if (this.saved === this.get_state()) return this.setup.open();
		frappe.confirm(__("Leave the setup? Your last changes are not saved."), () =>
			this.setup.open()
		);
	}
}
