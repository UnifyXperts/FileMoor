"""Uploads of large files from the browser straight to the bucket.

The server checks access and hands out a link for one key. The browser uploads to it. Then the server
checks the object and makes the File. The file is always private, because nobody looked at its content.
"""

import frappe
from frappe import _
from frappe.handler import check_write_permission
from frappe.model.document import Document
from frappe.utils import cint

from filemoor.filemoor.doctype.filemoor_storage.filemoor_storage import (
	FileMoorStorage,
	get_folder_storage,
	get_storage,
)
from filemoor.filemoor.locations import discard_object
from filemoor.filemoor.stored_file import FinishedUpload

UPLOAD_SECONDS = 6 * 60 * 60
MB = 1024 * 1024
FILE_FIELDS = ("file_name", "folder", "attached_to_doctype", "attached_to_name", "attached_to_field")


@frappe.whitelist(methods=["POST"])
def start_upload(
	file_name: str,
	size: int,
	folder: str | None = None,
	doctype: str | None = None,
	docname: str | None = None,
	fieldname: str | None = None,
) -> dict:
	"""A link that takes one file. The File record comes in `finish_upload`."""
	check_access(doctype, docname)
	file = frappe.get_doc(
		{
			"doctype": "File",
			"name": frappe.generate_hash(length=10),
			"file_name": file_name,
			"is_private": 1,
			"folder": "Home/Attachments" if doctype else folder or "Home",
			"attached_to_doctype": doctype,
			"attached_to_name": docname,
			"attached_to_field": fieldname,
		}
	)
	file.set_file_type()
	file.validate_file_extension()
	storage = get_upload_storage(file)
	if not 0 < size <= storage.direct_upload_limit * MB:
		frappe.throw(
			_("The file must be smaller than {0} MB.").format(storage.direct_upload_limit),
			title=_("File Too Large"),
		)
	upload = {
		"user": frappe.session.user,
		"name": file.name,
		"storage": storage.name,
		"key": storage.build_key(file),
		"size": size,
		"values": {field: file.get(field) for field in FILE_FIELDS},
	}
	frappe.cache.set_value(get_cache_key(file.name), upload, expires_in_sec=UPLOAD_SECONDS)
	return {"upload": file.name, "url": storage.get_bucket().presign_put(upload["key"], UPLOAD_SECONDS)}


@frappe.whitelist(methods=["POST"])
def finish_upload(upload: str) -> dict:
	"""Make the File for an object that the browser uploaded."""
	started = frappe.cache.get_value(get_cache_key(upload))
	if not started or started["user"] != frappe.session.user:
		frappe.throw(_("This upload is not known or took too long. Upload the file again."))
	values = started["values"]
	check_access(values["attached_to_doctype"], values["attached_to_name"])
	storage = get_storage(started["storage"])
	frappe.db.after_rollback.add(lambda: discard_object(storage.name, started["key"]))
	if storage.get_bucket().stat(started["key"]).size != started["size"]:
		frappe.throw(_("The file did not arrive complete. Upload it again."), title=_("Upload Failed"))
	file = frappe.get_doc({"doctype": "File", "name": started["name"], "is_private": 1, **values})
	file.flags.filemoor_upload = FinishedUpload(storage.name, started["key"], started["size"])
	file.insert(set_name=started["name"])
	frappe.cache.delete_value(get_cache_key(upload))
	return file.as_dict()


def extend_bootinfo(bootinfo: dict) -> None:
	bootinfo.filemoor_direct_uploads = cint(
		bool(frappe.db.exists("FileMoor Storage", {"enabled": 1, "direct_uploads": 1}))
	)


def check_access(doctype: str | None, docname: str | None) -> None:
	# Frappe limits which types a website user can upload, and it looks at the content for that
	if (
		frappe.session.user == "Guest"
		or not frappe.get_cached_doc("User", frappe.session.user).has_desk_access()
	):
		raise frappe.PermissionError(_("Only desk users can upload large files."))
	frappe.has_permission("File", "create", throw=True)
	check_write_permission(doctype, docname)


def get_upload_storage(file: Document) -> FileMoorStorage:
	storage = get_folder_storage(file.folder)
	if not storage or not storage.enabled or not storage.direct_uploads or storage.ignores(file):
		frappe.throw(
			_("Files in {0} do not go to a storage that takes large files. Use My Device instead.").format(
				frappe.bold(file.folder)
			),
			title=_("Not Available Here"),
		)
	return storage


def get_cache_key(upload: str) -> str:
	return f"filemoor:upload:{upload}"
