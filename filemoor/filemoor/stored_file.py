"""Extends Frappe's File, so that a file in a bucket acts like a file on disk."""

import os
import tempfile
import weakref
from dataclasses import dataclass

import filetype
import frappe
from frappe import _
from frappe.core.doctype.file.file import FILE_ENCODING_OPTIONS, OLE_FILE_SIGNATURE

from filemoor.filemoor.doctype.filemoor_storage.filemoor_storage import get_storage
from filemoor.filemoor.locations import discard_object, find_stored_file, is_key_used


@dataclass(frozen=True)
class FinishedUpload:
	"""An object that a browser put in the bucket for this File.

	Only server code can make one, because a request holds plain values and no Python objects.
	"""

	storage: str
	key: str
	size: int

	def get_values(self, file: "StoredFile") -> dict:
		return {
			"filemoor_storage": self.storage,
			"filemoor_key": self.key,
			"file_url": get_storage(self.storage).build_url(file, self.key),
			"file_size": self.size,
			"is_private": 1,
		}


class StoredFile:
	@property
	def is_stored(self) -> bool:
		"""True if a bucket holds this file."""
		return bool(self.get("filemoor_key"))

	@property
	def is_remote_file(self) -> bool:
		return self.is_stored or super().is_remote_file

	def before_insert(self):
		upload = self.flags.filemoor_upload
		if isinstance(upload, FinishedUpload):
			self.update(upload.get_values(self))
		else:
			self.set_location_from_url()
		super().before_insert()

	def before_validate(self):
		self.keep_location()
		super().before_validate()

	def on_trash(self):
		if self.is_stored and not is_key_used(self.filemoor_storage, self.filemoor_key, self.name):
			storage = get_storage(self.filemoor_storage)
			storage.ensure_enabled()
			# The object goes after the commit. By then the storage can be deleted too.
			self.flags.filemoor_bucket = storage.get_bucket()
		super().on_trash()

	def set_location_from_url(self) -> None:
		"""Point a copy of a stored file at the same object. Frappe copies only the URL when it amends.

		The key never comes from the caller. Otherwise anyone who can add a File could read any object
		in the bucket. Frappe then checks access to private files by this URL.
		"""
		self.filemoor_key = None
		source = find_stored_file(self.file_url)
		if not source:
			return
		self.filemoor_key = source.filemoor_key
		self.filemoor_storage = source.filemoor_storage
		self.file_url = source.file_url
		self.is_private = source.is_private
		self.file_size = source.file_size

	def keep_location(self) -> None:
		"""Undo a change to the key or URL. Only `transfers` moves a file."""
		previous = self.get_doc_before_save()
		if not previous:
			return
		self.filemoor_key = previous.filemoor_key
		if self.is_stored:
			self.file_url = previous.file_url

	def get_content(self, encodings=None) -> bytes | str:
		if not self.is_stored or self.get("content"):
			return super().get_content(encodings)
		content = get_storage(self.filemoor_storage).get_bucket().read(self.filemoor_key)
		self._content = decode_text(content, encodings or FILE_ENCODING_OPTIONS)
		return self._content

	def get_full_path(self) -> str:
		"""For a stored file, a temporary copy that lasts as long as this document object."""
		if not self.is_stored:
			return super().get_full_path()
		path = self.flags.filemoor_local_copy
		if not path or not os.path.exists(path):
			handle, path = tempfile.mkstemp(suffix=os.path.splitext(self.file_name)[1])
			os.close(handle)
			weakref.finalize(self, remove_if_exists, path)
			get_storage(self.filemoor_storage).get_bucket().download(self.filemoor_key, path)
			self.flags.filemoor_local_copy = path
		return path

	def exists_on_disk(self) -> bool:
		return False if self.is_stored else super().exists_on_disk()

	def validate_file_on_disk(self):
		return True if self.is_stored else super().validate_file_on_disk()

	def _delete_file_on_disk(self):
		if not self.is_stored:
			return super()._delete_file_on_disk()
		# Frappe would look for the URL's file name on disk, and delete an unrelated local file.
		self.delete_file_data_content(only_thumbnail=True)
		discard_object(self.filemoor_storage, self.filemoor_key, self.flags.filemoor_bucket)

	@frappe.whitelist()
	def optimize_file(self):
		if self.is_stored:
			frappe.throw(
				_("Clear Storage to bring this image back to this server, then optimize it."),
				title=_("Image Is in a Storage"),
			)
		super().optimize_file()


def decode_text(content: bytes, encodings: tuple[str, ...]) -> bytes | str:
	"""Return text as str and other content as bytes, as Frappe does for a local file."""
	if filetype.guess(content) or content.startswith(OLE_FILE_SIGNATURE):
		return content
	for encoding in encodings:
		try:
			return content.decode(encoding)
		except UnicodeDecodeError:
			continue
	return content


def remove_if_exists(path: str) -> None:
	if os.path.exists(path):
		os.remove(path)
