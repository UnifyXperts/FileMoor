"""How much space the files of each DocType use, where they are, and how fast that grows."""

import frappe
from frappe import _
from frappe.query_builder import Case
from frappe.query_builder.functions import Count, Sum
from frappe.utils import add_days, flt, now_datetime

BYTES_PER_MB = 1024 * 1024
PERIODS = {"last_30_days": 30, "last_365_days": 365}


def execute(filters: dict | None = None) -> tuple[list[dict], list[dict]]:
	return get_columns(), get_rows(frappe._dict(filters or {}))


def get_columns() -> list[dict]:
	size = {"fieldtype": "Float", "precision": 2, "width": 160}
	return [
		{"fieldname": "storage", "label": _("Storage"), "fieldtype": "Data", "width": 200},
		{"fieldname": "attached_to", "label": _("Attached To"), "fieldtype": "Data", "width": 200},
		{"fieldname": "files", "label": _("Files"), "fieldtype": "Int", "width": 100},
		{"fieldname": "size", "label": _("Size (MB)"), **size},
		{"fieldname": "last_30_days", "label": _("Added in 30 Days (MB)"), **size},
		{"fieldname": "last_365_days", "label": _("Added in 365 Days (MB)"), **size},
	]


def get_rows(filters: dict) -> list[dict]:
	file = frappe.qb.DocType("File")
	is_stored = file.filemoor_key.isnotnull() & (file.filemoor_key != "")
	storage = Case().when(is_stored, file.filemoor_storage).else_("")
	query = (
		frappe.qb.from_(file)
		.select(
			storage.as_("storage"),
			file.attached_to_doctype.as_("attached_to"),
			Count(file.name).as_("files"),
			Sum(file.file_size).as_("size"),
			*[sum_since(file, days).as_(name) for name, days in PERIODS.items()],
		)
		.where((file.is_folder == 0) & (is_stored | is_local(file)))
		.groupby(storage, file.attached_to_doctype)
	)
	if filters.storage:
		query = query.where(is_stored & (file.filemoor_storage == filters.storage))
	rows = query.run(as_dict=True)
	for row in rows:
		row.storage = row.storage or _("This Server")
		row.attached_to = _(row.attached_to) if row.attached_to else _("Not Attached")
		for column in ("size", *PERIODS):
			row[column] = flt(row[column]) / BYTES_PER_MB
	return sorted(rows, key=lambda row: row.size, reverse=True)


def is_local(file):
	return file.file_url.like("/files/%") | file.file_url.like("/private/files/%")


def sum_since(file, days: int):
	start = add_days(now_datetime(), -days)
	return Sum(Case().when(file.creation >= start, file.file_size).else_(0))
