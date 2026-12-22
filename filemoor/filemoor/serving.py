"""Answers /file/<File name>/<file name>."""

from urllib.parse import quote

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import cint
from frappe.utils.response import FORCE_DOWNLOAD_EXTENSIONS
from minio.error import S3Error
from werkzeug.exceptions import HTTPException
from werkzeug.utils import redirect
from werkzeug.wrappers import Response

from filemoor.filemoor.bucket import content_disposition
from filemoor.filemoor.doctype.filemoor_storage.filemoor_storage import (
	FileMoorStorage,
	get_storage,
	guess_content_type,
)
from filemoor.filemoor.locations import FILE_ROUTE, find_new_url, find_stored_files, get_cache_key


class OldLinkPage:
	"""Sends an old link to the place where the file is now.

	A file on this server has an address below /files. After it moved to a storage, that address still
	stands in emails and web pages. The same goes for a /file address after the file came back.
	"""

	def __init__(self, path: str, http_status_code: int | None = None):
		self.url = "/" + (path or "").strip("/")
		self.new_url = None

	def can_render(self) -> bool:
		# Frappe drops a final .html before it asks this class
		self.new_url = find_new_url(self.url) or find_new_url(f"{self.url}.html")
		return bool(self.new_url)

	def render(self) -> Response:
		return redirect_to(self.new_url)


def redirect_old_private_link() -> None:
	"""Frappe answers /private/files itself, before it asks a page renderer. So this runs first."""
	path = frappe.request.path
	if path.startswith("/private/files/") and (new_url := find_new_url(path)):
		raise HTTPException(response=redirect_to(new_url))


def redirect_to(url: str) -> Response:
	response = redirect(quote(url, safe="/:?&=%"), 302)
	response.headers["Cache-Control"] = "no-store"
	return response


class StoredFilePage:
	def __init__(self, path: str, http_status_code: int | None = None):
		self.url = "/" + (path or "").strip("/")
		self.files = []

	def can_render(self) -> bool:
		if not FILE_ROUTE.fullmatch(self.url):
			return False
		# Frappe drops a final .html before it asks this class
		self.files = find_stored_files(self.url) or find_stored_files(f"{self.url}.html")
		return bool(self.files)

	def render(self) -> Response:
		file = self.get_permitted_file()
		storage = get_storage(file.filemoor_storage)
		headers = {
			"content-type": guess_content_type(file.file_name),
			"content-disposition": content_disposition(file.file_name, bool(cint(frappe.form_dict.download))),
		}
		if storage.should_presign(file):
			return redirect_to_bucket(file, storage, headers)
		if file.file_name.lower().endswith(FORCE_DOWNLOAD_EXTENSIONS):
			# These can hold scripts, which must not run on this site's address.
			headers["content-disposition"] = content_disposition(file.file_name, True)
		return send_file(file, storage, headers)

	def get_permitted_file(self) -> Document:
		"""Access to any one of the copies is enough, as for Frappe's private files."""
		for row in self.files:
			file = frappe.get_doc("File", row.name)
			if file.is_downloadable():
				return file
		raise frappe.PermissionError(_("You don't have permission to access this file"))


def redirect_to_bucket(file: Document, storage: FileMoorStorage, headers: dict[str, str]) -> Response:
	url = storage.get_bucket().presign(file.filemoor_key, storage.presigned_url_expiration, headers)
	response = redirect(url, 302)
	response.headers["Cache-Control"] = "no-store"
	return response


def send_file(file: Document, storage: FileMoorStorage, headers: dict[str, str]) -> Response:
	headers = {**headers, "X-Content-Type-Options": "nosniff"}
	# werkzeug adds the charset to a text type
	mimetype = headers.pop("content-type")
	cache_key = get_cache_key(storage.name, file.filemoor_key)
	may_cache = not file.is_private and storage.cache_files_smaller_than > 0
	if may_cache and (content := frappe.cache.get_value(cache_key)):
		return Response(content, headers=headers, mimetype=mimetype)

	stream = open_stream(file, storage)
	if may_cache and stream.size < storage.cache_files_smaller_than:
		with stream:
			content = stream.read()
		frappe.cache.set_value(cache_key, content, expires_in_sec=storage.cache_expiration or None)
		return Response(content, headers=headers, mimetype=mimetype)

	headers["content-length"] = str(stream.size)
	response = Response(stream.chunks(storage.stream_chunk_size), headers=headers, mimetype=mimetype)
	response.call_on_close(stream.close)
	return response


def open_stream(file: Document, storage: FileMoorStorage):
	try:
		return storage.get_bucket().open(file.filemoor_key)
	except S3Error as error:
		if error.code != "NoSuchKey":
			raise
		frappe.log_error(title=f"FileMoor: {file.filemoor_key} is not in the bucket"[:140], defer_insert=True)
		raise frappe.PageDoesNotExistError from error
