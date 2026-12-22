"""Proves that a storage works, with real test files, before anyone depends on it."""

import io

import frappe
import requests
from frappe import _
from frappe.utils import get_url, now_datetime

from filemoor.filemoor.bucket import Bucket
from filemoor.filemoor.providers import explain_error

OK, FAIL, SKIPPED = "ok", "fail", "skipped"
TEST_CONTENT = b"FileMoor test file. You can delete it."
WEB_TIMEOUT = 10


class StorageCheck:
	"""Each check needs the ones before it, so the first failure skips the rest."""

	def __init__(self, storage):
		self.storage = storage
		self.results = []
		file_part = f"{frappe.local.site}/filemoor-check-{frappe.generate_hash(length=10)}.txt"
		prefix = f"{storage.key_prefix}/" if storage.key_prefix else ""
		self.private_key = f"{prefix}private/{file_part}"
		self.public_key = f"{prefix}public/{file_part}"
		self.written = []

	def run(self) -> list[dict]:
		steps = [
			(_("Find the bucket"), self.find_bucket),
			(_("Upload a test file"), self.upload),
			(_("Read it back"), self.read),
			(_("Strangers cannot open private files"), self.check_private),
		]
		if self.storage.public_base_url:
			steps.append((_("Everyone can open public files"), self.check_public))
		if self.storage.direct_uploads:
			steps.append((_("Browsers can upload to the bucket"), self.check_browser_upload))
		steps.append((_("Delete the test file"), self.delete))
		failed = False
		for label, step in steps:
			# The test file must go even if a check after the upload failed
			if failed and not (step == self.delete and self.written):
				self.add(label, SKIPPED, "")
				continue
			problem = self.get_problem(step)
			failed = failed or bool(problem)
			self.add(label, FAIL if problem else OK, problem or "")
		return self.results

	def get_problem(self, step) -> str | None:
		try:
			return step()
		except frappe.ValidationError as error:
			frappe.clear_last_message()
			return str(error)
		except Exception as error:
			return explain_error(error)

	def add(self, label: str, status: str, message: str) -> None:
		self.results.append({"label": label, "status": status, "message": message})

	def find_bucket(self) -> str | None:
		self.bucket: Bucket = self.storage.get_bucket()
		if not self.bucket.exists():
			return _("There is no bucket named {0}. Check the spelling and the region.").format(
				self.storage.bucket_name
			)

	def upload(self) -> None:
		keys = [self.private_key]
		if self.storage.public_base_url:
			keys.append(self.public_key)
		for key in keys:
			self.bucket.put(key, io.BytesIO(TEST_CONTENT), len(TEST_CONTENT), "text/plain")
			self.written.append(key)

	def read(self) -> str | None:
		if self.bucket.read(self.private_key) != TEST_CONTENT:
			return _("The file that came back is not the file that was sent.")

	def check_private(self) -> str | None:
		addresses = [self.bucket.get_plain_url(self.private_key)]
		if self.storage.public_base_url:
			addresses.append(f"{self.storage.public_base_url}/{self.private_key}")
		for address in addresses:
			if is_readable(address):
				return _(
					"Anyone can open private files at {0}. Allow public access to the public folder only."
				).format(address.split("/private/")[0])

	def check_public(self) -> str | None:
		if not is_readable(f"{self.storage.public_base_url}/{self.public_key}"):
			return _(
				"{0} does not give out public files yet. Check the public access steps. A new CDN can need a few minutes."
			).format(self.storage.public_base_url)

	def check_browser_upload(self) -> str | None:
		"""Ask the question that a browser asks before it uploads to another address."""
		origin = get_site_origin()
		response = requests.options(
			self.bucket.presign_put(self.private_key, 60),
			headers={"Origin": origin, "Access-Control-Request-Method": "PUT"},
			timeout=WEB_TIMEOUT,
		)
		if response.headers.get("Access-Control-Allow-Origin") not in ("*", origin):
			return _("The bucket does not let {0} upload files. Add the CORS rule.").format(origin)

	def delete(self) -> None:
		for key in self.written:
			self.bucket.remove(key)


def get_site_origin() -> str:
	return "/".join(get_url().split("/")[:3])


def is_readable(address: str) -> bool:
	"""Ask without a key, as a stranger would."""
	response = requests.get(address, timeout=WEB_TIMEOUT, allow_redirects=False)
	return response.ok and response.content == TEST_CONTENT


def passed(results: list[dict]) -> bool:
	return all(result["status"] == OK for result in results)


def record_check(name: str, results: list[dict]) -> None:
	frappe.db.set_value(
		"FileMoor Storage",
		name,
		{"last_check": "Passed" if passed(results) else "Failed", "last_checked_on": now_datetime()},
		update_modified=False,
	)
