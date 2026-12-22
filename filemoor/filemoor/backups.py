"""Copies site backups to a bucket: {Bucket Folder}/backups/{site}/{time}/{files}."""

import os
import re
import tempfile
from collections import defaultdict

import frappe
from frappe import _
from frappe.utils import add_days, now_datetime
from frappe.utils.backups import new_backup

from filemoor.filemoor.alerts import send_alert
from filemoor.filemoor.bucket import Bucket, content_disposition
from filemoor.filemoor.doctype.filemoor_storage.filemoor_storage import (
	FileMoorStorage,
	get_storage,
	guess_content_type,
)
from filemoor.filemoor.providers import explain_error

STORAGE = "FileMoor Storage"
JOB_TIMEOUT = 4 * 60 * 60
TIME_FORMAT = "%Y%m%d_%H%M%S"
BACKUP_NAME = re.compile(r"\d{8}_\d{6}")
MAX_LISTED = 10_000
LINK_SECONDS = 10 * 60
PATH_FIELDS = ("backup_path_db", "backup_path_conf", "backup_path_files", "backup_path_private_files")


@frappe.whitelist(methods=["GET"])
def get_backups(storage: str) -> list[dict]:
	"""The backups in the bucket, newest first."""
	frappe.only_for("System Manager")
	doc = get_storage(storage)
	files = list_backups(doc.get_bucket(), get_backup_folder(doc))
	return [
		{
			"name": name,
			"size": sum(item.size for item in files[name]),
			"files": [{"name": os.path.basename(item.key), "size": item.size} for item in files[name]],
		}
		for name in sorted(files, reverse=True)
	]


@frappe.whitelist(methods=["POST"])
def back_up_now(storage: str) -> None:
	frappe.only_for("System Manager")
	get_storage(storage).ensure_enabled()
	enqueue_backup(storage)


@frappe.whitelist(methods=["POST"])
def get_download_link(storage: str, backup: str, file: str) -> str:
	frappe.only_for("System Manager")
	doc = get_storage(storage)
	files = list_backups(doc.get_bucket(), get_backup_folder(doc)).get(backup, [])
	key = next((item.key for item in files if os.path.basename(item.key) == file), None)
	if not key:
		frappe.throw(_("This backup is not in the bucket any more."))
	headers = {"content-disposition": content_disposition(file, True)}
	return doc.get_bucket().presign(key, LINK_SECONDS, headers)


def queue_due_backups() -> None:
	"""Daily. A weekly backup is due six days after the last one, so a late scheduler does not skip a day."""
	storages = frappe.get_all(
		STORAGE,
		{"enabled": 1, "backup_frequency": ("is", "set")},
		["name", "backup_frequency", "last_backup", "last_backup_on"],
	)
	for storage in storages:
		is_recent = storage.last_backup_on and storage.last_backup_on > add_days(now_datetime(), -6)
		if storage.backup_frequency == "Weekly" and storage.last_backup == "Done" and is_recent:
			continue
		enqueue_backup(storage.name)


def enqueue_backup(storage: str) -> None:
	frappe.enqueue(
		back_up,
		queue="long",
		timeout=JOB_TIMEOUT,
		job_id=f"filemoor-backup-{storage}",
		deduplicate=True,
		storage=storage,
	)


def back_up(storage: str) -> None:
	doc = frappe.get_doc(STORAGE, storage)
	try:
		make_backup(doc)
		remove_old_backups(doc)
	except Exception as error:
		frappe.log_error(title=f"FileMoor could not back up to {storage}"[:140])
		record_backup(storage, "Failed")
		send_alert(doc, _("Backup to storage {0} failed").format(storage), explain_error(error))
	else:
		record_backup(storage, "Done")


def make_backup(storage: FileMoorStorage) -> None:
	bucket = storage.get_bucket()
	folder = f"{get_backup_folder(storage)}{now_datetime().strftime(TIME_FORMAT)}/"
	uploaded = []
	try:
		# On the disk of the site, because /tmp can be too small for a database
		with tempfile.TemporaryDirectory(
			prefix="filemoor-backup-", dir=frappe.get_site_path("private")
		) as local:
			backup = new_backup(force=True, ignore_files=not storage.backup_files, backup_path=local)
			for path in [getattr(backup, field) for field in PATH_FIELDS]:
				if not (path and os.path.exists(path)):
					continue
				key = f"{folder}{os.path.basename(path)}"
				uploaded.append(key)
				bucket.put_file(key, path, guess_content_type(path))
	except Exception:
		# Half a backup looks like a good one in the list
		for key in uploaded:
			bucket.remove(key)
		raise


def remove_old_backups(storage: FileMoorStorage) -> None:
	bucket = storage.get_bucket()
	files = list_backups(bucket, get_backup_folder(storage))
	for name in sorted(files, reverse=True)[max(storage.backups_to_keep, 1) :]:
		for item in files[name]:
			bucket.remove(item.key)


def list_backups(bucket: Bucket, folder: str) -> dict[str, list]:
	files = defaultdict(list)
	for item in bucket.list(folder, None, MAX_LISTED):
		name = item.key.removeprefix(folder).split("/")[0]
		if BACKUP_NAME.fullmatch(name):
			files[name].append(item)
	return files


def get_backup_folder(storage: FileMoorStorage) -> str:
	path = f"backups/{frappe.local.site}/"
	return f"{storage.key_prefix}/{path}" if storage.key_prefix else path


def record_backup(storage: str, status: str) -> None:
	frappe.db.set_value(
		STORAGE, storage, {"last_backup": status, "last_backup_on": now_datetime()}, update_modified=False
	)
