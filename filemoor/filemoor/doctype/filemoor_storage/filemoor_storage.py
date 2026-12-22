import mimetypes
import os

import frappe
from frappe import _
from frappe.core.doctype.file.utils import get_safe_file_name
from frappe.model.document import Document
from frappe.utils import validate_email_address

from filemoor.filemoor.bucket import Bucket
from filemoor.filemoor.providers import (
	AMAZON_S3,
	CLOUDFLARE_R2,
	clean_endpoint,
	explain_error,
	get_aws_endpoint,
	is_aws_region,
)

ACCESS_KEY_VARIABLES = ("AWS_ACCESS_KEY_ID", "MINIO_ACCESS_KEY", "MINIO_ROOT_USER")
SECRET_KEY_VARIABLES = ("AWS_SECRET_ACCESS_KEY", "MINIO_SECRET_KEY", "MINIO_ROOT_PASSWORD")
LOCATION_FIELDS = ("endpoint", "bucket_name", "region")
CONNECTION_FIELDS = (*LOCATION_FIELDS, "secure", "access_key", "secret_key")
MIN_CHUNK_SIZE = 8192
# One upload request to S3 takes 5 GB at most
MAX_DIRECT_UPLOAD_MB = 5000
MAX_PRESIGNED_SECONDS = 7 * 24 * 60 * 60
# Keeps the whole key below the 500 characters of File.filemoor_key.
MAX_BASE_NAME_LENGTH = 100
MAX_PREFIX_LENGTH = 200


class FileMoorStorage(Document):
	# begin: auto-generated types
	# This code is auto-generated. Do not modify anything in this block.

	from typing import TYPE_CHECKING

	if TYPE_CHECKING:
		from frappe.types import DF

		from filemoor.filemoor.doctype.filemoor_folder.filemoor_folder import FileMoorFolder
		from filemoor.filemoor.doctype.filemoor_ignored_doctype.filemoor_ignored_doctype import (
			FileMoorIgnoredDocType,
		)

		access_key: DF.Data | None
		alert_emails: DF.SmallText | None
		archive_after_days: DF.Int
		archive_storage: DF.Link | None
		backup_files: DF.Check
		backup_frequency: DF.Literal["", "Daily", "Weekly"]
		backups_to_keep: DF.Int
		bucket_name: DF.Data
		cache_expiration: DF.Int
		cache_files_smaller_than: DF.Int
		daily_check: DF.Check
		direct_upload_limit: DF.Int
		direct_uploads: DF.Check
		enabled: DF.Check
		endpoint: DF.Data
		folders: DF.TableMultiSelect[FileMoorFolder]
		ignored_doctypes: DF.TableMultiSelect[FileMoorIgnoredDocType]
		key_prefix: DF.Data | None
		last_backup: DF.Literal["", "Done", "Failed"]
		last_backup_on: DF.Datetime | None
		last_check: DF.Literal["", "Passed", "Failed"]
		last_checked_on: DF.Datetime | None
		presigned_mimetypes: DF.SmallText | None
		presigned_url_expiration: DF.Int
		provider: DF.Literal["Amazon S3", "Cloudflare R2", "MinIO", "Other"]
		public_base_url: DF.Data | None
		region: DF.Data
		secret_key: DF.Password | None
		secure: DF.Check
		setup_complete: DF.Check
		stream_chunk_size: DF.Int
		title: DF.Data
		use_presigned_urls: DF.Check
	# end: auto-generated types

	def validate(self):
		self.clean_addresses()
		self.validate_folders()
		self.validate_limits()
		self.validate_automation()
		self.warn_about_stored_files()
		if not self.flags.skip_connection_check and self.any_changed(CONNECTION_FIELDS):
			self.check_connection()

	def on_trash(self):
		if count := self.count_files():
			frappe.throw(
				_("Storage {0} still holds {1} files. Move or delete them first.").format(
					frappe.bold(self.name), count
				),
				title=_("Storage In Use"),
			)

	def check_connection(self) -> None:
		try:
			found = self.get_bucket().exists()
		except frappe.ValidationError:
			raise
		except Exception as error:
			frappe.throw(explain_error(error), title=_("Connection Failed"))
		if not found:
			frappe.throw(
				_("Bucket {0} does not exist.").format(self.bucket_name), title=_("Bucket Not Found")
			)

	def get_bucket(self) -> Bucket:
		access_key = self.access_key or read_environment(ACCESS_KEY_VARIABLES)
		secret_key = self.get_password("secret_key", raise_exception=False) or read_environment(
			SECRET_KEY_VARIABLES
		)
		if not (access_key and secret_key):
			frappe.throw(
				_("Storage {0} has no Access Key or no Secret Key.").format(self.title),
				title=_("Keys Missing"),
			)
		return Bucket(
			endpoint=self.endpoint,
			name=self.bucket_name,
			region=self.region,
			secure=bool(self.secure),
			access_key=access_key,
			secret_key=secret_key,
		)

	def ensure_enabled(self) -> None:
		if not self.enabled:
			frappe.throw(
				_("Storage {0} is disabled, so its files cannot be added, moved or deleted.").format(
					frappe.bold(self.name)
				),
				title=_("Storage Disabled"),
			)

	def ignores(self, file: Document) -> bool:
		return bool(file.attached_to_doctype) and file.attached_to_doctype in self.get_ignored_doctypes()

	def get_ignored_doctypes(self) -> set[str]:
		return {row.ignored_doctype for row in self.ignored_doctypes}

	def ensure_accepts(self, file: Document) -> None:
		self.ensure_enabled()
		if self.ignores(file):
			frappe.throw(
				_("Storage {0} does not take files attached to {1}.").format(
					frappe.bold(self.name), _(file.attached_to_doctype)
				),
				title=_("DocType Ignored"),
			)

	def same_bucket(self, other: "FileMoorStorage") -> bool:
		return all(self.get(field) == other.get(field) for field in LOCATION_FIELDS)

	def build_key(self, file: Document) -> str:
		"""The File name (a random hash) makes the key unique, so no upload replaces another object."""
		base, extension = os.path.splitext(get_safe_file_name(file.file_name))
		visibility = "private" if file.is_private else "public"
		file_part = f"{base[:MAX_BASE_NAME_LENGTH]}-{file.name}{extension}"
		key = f"{visibility}/{frappe.local.site}/{file_part}"
		return f"{self.key_prefix}/{key}" if self.key_prefix else key

	def build_url(self, file: Document, key: str) -> str:
		if self.public_base_url and not file.is_private:
			return f"{self.public_base_url}/{key}"
		return f"/file/{file.name}/{get_safe_file_name(file.file_name)}"

	def should_presign(self, file: Document) -> bool:
		if not self.use_presigned_urls:
			return False
		prefixes = [line.strip() for line in (self.presigned_mimetypes or "").splitlines() if line.strip()]
		return not prefixes or guess_content_type(file.file_name).startswith(tuple(prefixes))

	def count_files(self) -> int:
		return frappe.db.count("File", {"filemoor_storage": self.name})

	def clean_addresses(self) -> None:
		self.region = (self.region or "").strip()
		self.bucket_name = (self.bucket_name or "").strip()
		if self.provider == AMAZON_S3:
			self.set_aws_address()
		self.endpoint = clean_endpoint(self.endpoint)
		if not self.endpoint:
			frappe.throw(_("Enter the Endpoint."), title=_("Endpoint Missing"))
		self.key_prefix = "/".join(part for part in (self.key_prefix or "").strip().split("/") if part)
		if ".." in self.key_prefix.split("/") or len(self.key_prefix) > MAX_PREFIX_LENGTH:
			frappe.throw(_("Bucket Folder is not valid."), title=_("Invalid Bucket Folder"))
		self.public_base_url = (self.public_base_url or "").strip().rstrip("/")
		if self.public_base_url and not self.public_base_url.startswith(("https://", "http://")):
			frappe.throw(
				_("Public Base URL must start with https:// or http://."), title=_("Invalid Public Base URL")
			)

		if self.public_base_url and self.provider == CLOUDFLARE_R2:
			frappe.throw(
				_(
					"Cloudflare R2 makes a whole bucket public, with its private files. Leave Public Base URL empty."
				),
				title=_("Not Safe With R2"),
			)

	def set_aws_address(self) -> None:
		if not is_aws_region(self.region):
			frappe.throw(
				_("Select the AWS region of the bucket, such as us-east-1."), title=_("Invalid Region")
			)
		self.endpoint = get_aws_endpoint(self.region)
		self.secure = 1

	def validate_folders(self) -> None:
		folders = [row.folder for row in self.folders]
		if not folders:
			return
		if not_folders := frappe.get_all("File", {"name": ("in", folders), "is_folder": 0}, pluck="name"):
			frappe.throw(_("{0} is not a folder.").format(not_folders[0]), title=_("Invalid Folder"))
		taken = frappe.get_all(
			"FileMoor Folder",
			filters={"folder": ("in", folders), "parent": ("!=", self.name), "parenttype": self.doctype},
			fields=["folder", "parent"],
			limit=1,
		)
		if taken:
			frappe.throw(
				_("Folder {0} already uses storage {1}.").format(
					frappe.bold(taken[0].folder), frappe.bold(taken[0].parent)
				),
				title=_("Folder In Use"),
			)

	def validate_limits(self) -> None:
		self.stream_chunk_size = max(self.stream_chunk_size or 0, MIN_CHUNK_SIZE)
		if self.use_presigned_urls and not 0 < self.presigned_url_expiration <= MAX_PRESIGNED_SECONDS:
			frappe.throw(
				_("Presigned URL Expiration must be from 1 to {0} seconds.").format(MAX_PRESIGNED_SECONDS),
				title=_("Invalid Expiration"),
			)

	def validate_automation(self) -> None:
		for address in self.get_alert_emails():
			validate_email_address(address, throw=True)
		if self.backup_frequency and self.backups_to_keep < 1:
			frappe.throw(_("Keep at least 1 backup."), title=_("Invalid Number of Backups"))
		if self.direct_uploads and not 0 < self.direct_upload_limit <= MAX_DIRECT_UPLOAD_MB:
			frappe.throw(
				_("Largest File must be from 1 to {0} MB.").format(MAX_DIRECT_UPLOAD_MB),
				title=_("Invalid Upload Limit"),
			)
		if not self.archive_after_days:
			self.archive_storage = None
		elif not self.archive_storage:
			frappe.throw(_("Select the Archive Storage."), title=_("Archive Storage Missing"))
		self.validate_archive_chain()

	def validate_archive_chain(self) -> None:
		"""Storages that archive to each other would move the same files every day."""
		seen, target = {self.name}, self.archive_storage
		while target:
			if target in seen:
				frappe.throw(
					_("Storage {0} would archive its files back to itself.").format(frappe.bold(self.name)),
					title=_("Archive Goes in a Circle"),
				)
			seen.add(target)
			target = frappe.db.get_value(self.doctype, target, "archive_storage")

	def get_alert_emails(self) -> list[str]:
		return [line.strip() for line in (self.alert_emails or "").splitlines() if line.strip()]

	def warn_about_stored_files(self) -> None:
		if self.is_new() or not self.any_changed(LOCATION_FIELDS):
			return
		if count := self.count_files():
			frappe.msgprint(
				_(
					"This storage holds {0} files. They stop working unless they are also in the new location."
				).format(count),
				title=_("Location Changed"),
				indicator="orange",
			)

	def any_changed(self, fields: tuple[str, ...]) -> bool:
		return self.is_new() or any(self.has_value_changed(field) for field in fields)


def get_storage(name: str) -> FileMoorStorage:
	return frappe.get_cached_doc("FileMoor Storage", name)


def get_folder_storage(folder: str | None) -> FileMoorStorage | None:
	"""The storage of this folder, else the storage of Home."""
	for name in dict.fromkeys((folder, "Home")):
		storage = name and frappe.db.get_value(
			"FileMoor Folder", {"folder": name, "parenttype": "FileMoor Storage"}, "parent"
		)
		if storage:
			return get_storage(storage)
	return None


def guess_content_type(file_name: str) -> str:
	return mimetypes.guess_type(file_name)[0] or "application/octet-stream"


def read_environment(names: tuple[str, ...]) -> str | None:
	return next((os.environ[name] for name in names if os.environ.get(name)), None)
