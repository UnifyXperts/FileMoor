"""Server side of the FileMoor Setup page.

Every save goes through `FileMoorStorage.save()`, so the rules of the form apply here too. The secret
key never goes to the browser. The page learns only whether one is stored, and an empty secret in a save
means "keep the stored one".
"""

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.query_builder.functions import Count, Sum
from frappe.utils import cint, now_datetime

from filemoor.filemoor.checks import StorageCheck, get_site_origin, passed, record_check
from filemoor.filemoor.doctype.filemoor_move.filemoor_move import get_active_moves
from filemoor.filemoor.providers import get_cors_rule, get_direct_url
from filemoor.filemoor.providers import get_policies as build_policies

STORAGE = "FileMoor Storage"
SECRET = "secret_key"
# What the page can write. Anything else in a save is ignored.
FIELDS = (
	"title",
	"provider",
	"endpoint",
	"secure",
	"region",
	"bucket_name",
	"key_prefix",
	"access_key",
	"use_presigned_urls",
	"presigned_mimetypes",
	"public_base_url",
	"daily_check",
	"alert_emails",
	"backup_frequency",
	"backup_files",
	"backups_to_keep",
	"archive_after_days",
	"archive_storage",
	"direct_uploads",
	"direct_upload_limit",
)
NUMBER_FIELDS = (
	"secure",
	"use_presigned_urls",
	"daily_check",
	"backup_files",
	"backups_to_keep",
	"archive_after_days",
	"direct_uploads",
	"direct_upload_limit",
)
# System files that Frappe and ERPNext make and delete often. A bucket only slows them down.
SYSTEM_DOCTYPES = ("Prepared Report", "Data Import", "Repost Item Valuation")


@frappe.whitelist(methods=["GET"])
def get_overview() -> dict:
	frappe.only_for("System Manager")
	names = frappe.get_all(STORAGE, order_by="creation", pluck="name")
	usage = get_usage()
	return {
		"storages": [get_card(frappe.get_doc(STORAGE, name), usage) for name in names],
		"moves": get_active_moves(),
	}


@frappe.whitelist(methods=["GET"])
def get_storage_values(name: str | None = None) -> dict:
	"""What the wizard starts with: a saved storage, or the defaults of a new one."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc(STORAGE, name) if name else frappe.new_doc(STORAGE)
	values = {field: doc.get(field) for field in FIELDS}
	values["folders"] = [row.folder for row in doc.folders]
	values["ignored_doctypes"] = (
		[row.ignored_doctype for row in doc.ignored_doctypes] if name else get_system_doctypes()
	)
	return {
		"values": values,
		"has_secret": bool(name and doc.get_password(SECRET, raise_exception=False)),
		"has_files": bool(name and doc.count_files()),
		"enabled": doc.enabled,
		"setup_complete": doc.setup_complete,
		"other_storages": frappe.get_all(STORAGE, {"name": ("!=", name or "")}, pluck="name"),
		"taken_folders": get_taken_folders(name),
		"folders": frappe.get_all("File", {"is_folder": 1}, pluck="name", order_by="name"),
	}


@frappe.whitelist(methods=["POST"])
def get_policies(values: str | dict) -> dict:
	"""The policies and the public address for the values on the page, before they are saved."""
	frappe.only_for("System Manager")
	doc = apply_values(frappe.new_doc(STORAGE), values)
	doc.clean_addresses()
	return {
		"policies": build_policies(doc),
		"direct_url": get_direct_url(doc),
		"cors": get_cors_rule(get_site_origin()),
	}


@frappe.whitelist(methods=["POST"])
def check_storage(values: str | dict | None = None, name: str | None = None) -> dict:
	"""Test the values on the page. Without values, test the saved storage and record the result."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc(STORAGE, name) if name else frappe.new_doc(STORAGE)
	if values:
		apply_values(doc, values)
		doc.clean_addresses()
	results = StorageCheck(doc).run()
	if name and not values:
		record_check(name, results)
	return {"passed": passed(results), "results": results}


@frappe.whitelist(methods=["POST"])
def save_storage(values: str | dict, name: str | None = None) -> str:
	"""A new storage stays off until `finish_setup`, so an unfinished one never takes files."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc(STORAGE, name) if name else frappe.new_doc(STORAGE)
	if not name:
		doc.update({"enabled": 0, "setup_complete": 0})
	# The page ran the full check already. This one would repeat its first step.
	doc.flags.skip_connection_check = True
	values = frappe.parse_json(values)
	new_title = (values.get("title") or "").strip()
	apply_values(doc, {**values, "title": doc.name if name else new_title})
	doc.save()
	if name and new_title and new_title != name:
		return frappe.rename_doc(STORAGE, name, new_title, show_alert=False)
	return doc.name


@frappe.whitelist(methods=["POST"])
def finish_setup(name: str) -> dict:
	"""Turn the storage on, but only if every check passes."""
	frappe.only_for("System Manager")
	doc = frappe.get_doc(STORAGE, name)
	results = StorageCheck(doc).run()
	record_check(name, results)
	if passed(results):
		doc.reload()
		doc.update({"enabled": 1, "setup_complete": 1})
		doc.save()
	return {"passed": passed(results), "results": results}


@frappe.whitelist(methods=["POST"])
def set_enabled(name: str, enabled: int) -> None:
	frappe.only_for("System Manager")
	doc = frappe.get_doc(STORAGE, name)
	if cint(enabled) and not doc.setup_complete:
		frappe.throw(_("Finish the setup of {0} first.").format(frappe.bold(name)))
	doc.enabled = cint(enabled)
	doc.save()


def apply_values(doc: Document, values: str | dict) -> Document:
	values = frappe.parse_json(values)
	for field in FIELDS:
		if field in values:
			doc.set(
				field, cint(values[field]) if field in NUMBER_FIELDS else str(values[field] or "").strip()
			)
	if values.get(SECRET):
		doc.set(SECRET, str(values[SECRET]).strip())
	for table, field in (("folders", "folder"), ("ignored_doctypes", "ignored_doctype")):
		new_rows = [str(value) for value in values.get(table) or []]
		# Setting equal rows again would fill the history of the storage
		if table in values and new_rows != [row.get(field) for row in doc.get(table)]:
			doc.set(table, [{field: value} for value in new_rows])
	return doc


def get_card(doc: Document, usage: dict) -> dict:
	files, size = usage.get(doc.name, (0, 0))
	fields = (
		"name",
		"provider",
		"bucket_name",
		"region",
		"endpoint",
		"key_prefix",
		"enabled",
		"setup_complete",
	)
	return {
		**{
			field: doc.get(field)
			for field in (
				*fields,
				"last_check",
				"last_checked_on",
				"last_backup",
				"last_backup_on",
				"backup_frequency",
			)
		},
		"folders": [row.folder for row in doc.folders],
		"files": files,
		"size": size,
	}


def get_usage() -> dict[str, tuple[int, int]]:
	file = frappe.qb.DocType("File")
	rows = (
		frappe.qb.from_(file)
		.select(file.filemoor_storage, Count(file.name), Sum(file.file_size))
		.where(file.filemoor_key.isnotnull() & (file.filemoor_key != ""))
		.groupby(file.filemoor_storage)
	).run()
	return {storage: (count, cint(size)) for storage, count, size in rows}


def get_taken_folders(name: str | None) -> dict[str, str]:
	rows = frappe.get_all("FileMoor Folder", {"parenttype": STORAGE}, ["folder", "parent"])
	return {row.folder: row.parent for row in rows if row.parent != name}


def get_system_doctypes() -> list[str]:
	return frappe.get_all("DocType", {"name": ("in", SYSTEM_DOCTYPES)}, pluck="name")
