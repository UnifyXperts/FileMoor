"""Which File records point at which object."""

import re

import frappe
from frappe.core.doctype.file.utils import get_safe_file_name
from frappe.model.document import Document
from frappe.utils import get_url

from filemoor.filemoor.bucket import Bucket
from filemoor.filemoor.doctype.filemoor_storage.filemoor_storage import get_storage

FILE_ROUTE = re.compile(r"/file/([^/]+)/([^/]+)")
LOCATION_FIELDS = ["name", "file_url", "filemoor_key", "filemoor_storage", "is_private", "file_size"]


def find_stored_files(url: str | None) -> list[dict]:
	"""The File records that this URL opens. Copies of a file share its URL."""
	if not url:
		return []
	url = url.removeprefix(get_url())
	files = frappe.get_all(
		"File", filters={"file_url": url, "filemoor_key": ("is", "set")}, fields=LOCATION_FIELDS
	)
	return files or find_by_route(url)


def find_by_route(url: str) -> list[dict]:
	"""An old /file/ link still opens the file after its URL changed, for example when it became public."""
	match = FILE_ROUTE.fullmatch(url)
	if not match:
		return []
	name, file_name = match.groups()
	files = frappe.get_all(
		"File",
		filters={"name": name, "filemoor_key": ("is", "set")},
		fields=[*LOCATION_FIELDS, "file_name"],
	)
	return [file for file in files if get_safe_file_name(file.file_name) == file_name]


def find_new_url(url: str) -> str | None:
	"""Where a file is now, if this was its address before it moved."""
	if match := FILE_ROUTE.fullmatch(url):
		file = frappe.db.get_value("File", match[1], ["file_url", "file_name", "filemoor_key"], as_dict=True)
		is_back = file and not file.filemoor_key and get_safe_file_name(file.file_name) == match[2]
		return file.file_url if is_back else None
	if not url.startswith(("/files/", "/private/files/")):
		return None
	new_url = frappe.db.get_value(
		"File", {"filemoor_old_url": url, "filemoor_key": ("is", "set")}, "file_url"
	)
	# A newer file on this server can have the same address
	return new_url if new_url and not frappe.db.exists("File", {"file_url": url}) else None


def find_stored_file(url: str | None) -> dict | None:
	return next(iter(find_stored_files(url)), None)


def get_files_with_key(storage: str, key: str) -> list[str]:
	return frappe.get_all("File", {"filemoor_storage": storage, "filemoor_key": key}, pluck="name")


def is_key_used(storage: str, key: str, except_file: str | None = None) -> bool:
	return any(name != except_file for name in get_files_with_key(storage, key))


def discard_object(storage: str, key: str, bucket: Bucket | None = None) -> None:
	"""Delete an object that no File uses. Runs after the transaction ends, so it logs and does not raise."""
	if is_key_used(storage, key):
		return
	try:
		frappe.cache.delete_value(get_cache_key(storage, key))
		(bucket or get_storage(storage).get_bucket()).remove(key)
	except Exception:
		frappe.log_error(title=f"FileMoor could not delete {key}"[:140], defer_insert=True)


def repoint_parent_field(file: Document, old_url: str, new_url: str) -> None:
	"""Update the Attach field that shows this file, or its link breaks."""
	doctype, name = file.attached_to_doctype, file.attached_to_name
	if not (doctype and name) or not frappe.db.exists("DocType", doctype):
		return
	meta = frappe.get_meta(doctype)
	if meta.get("is_virtual"):
		return
	for field in meta.get("fields", {"fieldtype": ("in", ("Attach", "Attach Image"))}):
		if meta.issingle:
			if frappe.db.get_single_value(doctype, field.fieldname) == old_url:
				frappe.db.set_single_value(doctype, field.fieldname, new_url)
		elif frappe.db.get_value(doctype, name, field.fieldname) == old_url:
			frappe.db.set_value(doctype, name, field.fieldname, new_url, update_modified=False)


def get_cache_key(storage: str, key: str) -> str:
	return f"filemoor:{storage}:{key}"
