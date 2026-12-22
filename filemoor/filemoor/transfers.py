"""Moves files between this server and the buckets.

A move first makes the new copy, then the database points at it. The old copy goes only after the
commit, and a rollback removes the new copy. So a failure at any point leaves one good copy.
"""

import hashlib
import os
from functools import partial

import frappe
from frappe import _
from frappe.core.doctype.file.file import URL_PREFIXES
from frappe.core.doctype.file.utils import generate_file_name, get_safe_file_name
from frappe.model.document import Document
from frappe.utils import cint, get_files_path

from filemoor.filemoor.doctype.filemoor_storage.filemoor_storage import (
	FileMoorStorage,
	get_folder_storage,
	get_storage,
	guess_content_type,
)
from filemoor.filemoor.locations import discard_object, get_files_with_key, repoint_parent_field
from filemoor.filemoor.stored_file import remove_if_exists

COPIED_FIELDS = (
	"filemoor_storage",
	"filemoor_key",
	"filemoor_old_url",
	"file_url",
	"is_private",
	"content_hash",
)


def before_save(doc: Document, method: str | None = None) -> None:
	if doc.is_folder:
		return
	previous = doc.get_doc_before_save()
	if not previous:
		store_new_file(doc)
	elif not previous.filemoor_key:
		if doc.filemoor_storage:
			store_existing_file(doc)
	elif not doc.filemoor_storage:
		bring_back(doc, previous)
	elif doc.filemoor_storage != previous.filemoor_storage or cint(doc.is_private) != previous.is_private:
		relocate(doc, previous)


def store_new_file(doc: Document) -> None:
	if doc.filemoor_key:
		return  # a copy of a file that is already stored
	storage = choose_storage(doc)
	doc.filemoor_storage = None
	if not storage:
		return
	path, old_url = doc.get_full_path(), doc.file_url
	try:
		upload(doc, storage, path)
	except Exception:
		frappe.log_error(title=f"FileMoor could not store {doc.file_name}"[:140], defer_insert=True)
		frappe.msgprint(
			_("Could not reach storage {0}. {1} is saved on this server.").format(
				frappe.bold(storage.name), frappe.utils.escape_html(doc.file_name)
			),
			indicator="orange",
			alert=True,
		)
		return
	remove_local_file(path, old_url)


def choose_storage(doc: Document) -> FileMoorStorage | None:
	if is_link(doc):
		return None
	if doc.filemoor_storage:
		storage = get_storage(doc.filemoor_storage)
		storage.ensure_accepts(doc)
		return storage
	storage = get_folder_storage(doc.folder)
	return storage if storage and storage.enabled and not storage.ignores(doc) else None


def store_existing_file(doc: Document) -> None:
	if is_link(doc):
		frappe.throw(_("This file is a link. Only a file on this server can move to a storage."))
	storage = get_storage(doc.filemoor_storage)
	storage.ensure_accepts(doc)
	path, old_url = doc.get_full_path(), doc.file_url
	copies = frappe.get_all("File", {"file_url": old_url, "name": ("!=", doc.name)}, pluck="name")
	with explain_failure(doc):
		upload(doc, storage, path)
	doc.filemoor_old_url = old_url
	repoint_parent_field(doc, old_url, doc.file_url)
	move_copies(doc, copies)
	frappe.db.after_commit.add(partial(remove_local_file, path, old_url))


def upload(doc: Document, storage: FileMoorStorage, path: str) -> None:
	key = storage.build_key(doc)
	frappe.db.after_rollback.add(partial(discard_object, storage.name, key))
	# The path comes from Frappe, which keeps it inside the files folder of the site
	with open(path, "rb") as stream:  # nosemgrep: frappe-security-file-traversal
		storage.get_bucket().put(key, stream, os.path.getsize(path), guess_content_type(doc.file_name))
	set_location(doc, storage, key)


def bring_back(doc: Document, previous: Document) -> None:
	storage = get_storage(previous.filemoor_storage)
	storage.ensure_enabled()
	file_name = generate_file_name(get_safe_file_name(doc.file_name), is_private=doc.is_private)
	path = get_files_path(file_name, is_private=doc.is_private)
	frappe.db.after_rollback.add(partial(remove_if_exists, path))
	with explain_failure(doc):
		storage.get_bucket().download(previous.filemoor_key, path)
	doc.filemoor_key = None
	doc.file_url = f"/private/files/{file_name}" if doc.is_private else f"/files/{file_name}"
	# Without the hash, Frappe never deletes the local file.
	doc.content_hash = hash_file(path)
	finish_move(doc, previous)


def relocate(doc: Document, previous: Document) -> None:
	"""Move to another storage, or between the public and private folders of the bucket."""
	source, target = get_storage(previous.filemoor_storage), get_storage(doc.filemoor_storage)
	source.ensure_enabled()
	if source.name == target.name:
		target.ensure_enabled()
	else:
		target.ensure_accepts(doc)
	old_key, new_key = previous.filemoor_key, target.build_key(doc)
	if source.same_bucket(target) and old_key == new_key:
		set_location(doc, target, new_key)
		update_copies(doc, previous)
		return
	frappe.db.after_rollback.add(partial(discard_object, target.name, new_key))
	with explain_failure(doc):
		copy_object(source, old_key, target, new_key)
	set_location(doc, target, new_key)
	finish_move(doc, previous)


def copy_object(source: FileMoorStorage, old_key: str, target: FileMoorStorage, new_key: str) -> None:
	if source.same_bucket(target):
		target.get_bucket().copy(old_key, new_key)
		return
	with source.get_bucket().open(old_key) as stream:
		target.get_bucket().put(new_key, stream, stream.size, stream.content_type)


def finish_move(doc: Document, previous: Document) -> None:
	update_copies(doc, previous)
	frappe.db.after_commit.add(partial(discard_object, previous.filemoor_storage, previous.filemoor_key))


def update_copies(doc: Document, previous: Document) -> None:
	"""Every File that shares the object moves with it, like files that share a path on disk.

	If a copy stayed behind, a file that was made private would remain public through that copy.
	"""
	repoint_parent_field(doc, previous.file_url, doc.file_url)
	names = get_files_with_key(previous.filemoor_storage, previous.filemoor_key)
	move_copies(doc, [name for name in names if name != doc.name])


def move_copies(doc: Document, names: list[str]) -> None:
	doc.flags.filemoor_copies = len(names)
	for name in names:
		copy = frappe.get_doc("File", name)
		repoint_parent_field(copy, copy.file_url, doc.file_url)
		copy.db_set(
			{field: doc.get(field) for field in COPIED_FIELDS},
			update_modified=False,
		)


def set_location(doc: Document, storage: FileMoorStorage, key: str) -> None:
	doc.filemoor_storage = storage.name
	doc.filemoor_key = key
	doc.file_url = storage.build_url(doc, key)
	# Frappe uses the hash to find copies on disk. This file has none.
	doc.content_hash = None


def remove_local_file(path: str, url: str) -> None:
	"""Frappe lets files with the same content share one path, so check for other users first."""
	if not frappe.db.exists("File", {"file_url": url}):
		remove_if_exists(path)


def is_link(doc: Document) -> bool:
	return not doc.file_url or doc.file_url.startswith(URL_PREFIXES)


def hash_file(path: str) -> str:
	# The path comes from Frappe, which keeps it inside the files folder of the site
	with open(path, "rb") as stream:  # nosemgrep: frappe-security-file-traversal
		return hashlib.file_digest(stream, partial(hashlib.md5, usedforsecurity=False)).hexdigest()


class explain_failure:
	"""Log an S3 error and show a message that names the file."""

	def __init__(self, doc: Document):
		self.file_name = doc.file_name

	def __enter__(self) -> None:
		return None

	def __exit__(self, error_type, error, _traceback) -> None:
		if error is None or not isinstance(error, Exception) or isinstance(error, frappe.ValidationError):
			return
		frappe.log_error(title=f"FileMoor could not move {self.file_name}"[:140], defer_insert=True)
		frappe.throw(
			_("Could not move {0}. The file stays where it was. See Error Log for the cause.").format(
				frappe.utils.escape_html(self.file_name)
			),
			title=_("Move Failed"),
		)
