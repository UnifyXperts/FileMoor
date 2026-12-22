"""Finds objects of this site that no File uses, and deletes them on request.

Only the folder of this site counts. The bucket can also hold the files of other sites, and backups.
"""

from datetime import UTC, datetime, timedelta

import frappe
from frappe import _

from filemoor.filemoor.bucket import Bucket, BucketObject
from filemoor.filemoor.doctype.filemoor_storage.filemoor_storage import FileMoorStorage, get_storage

SCAN_SIZE = 1000
MAX_DELETE = 200
# A new object can belong to an upload that is not finished yet.
MIN_AGE = timedelta(days=1)
FOLDERS = ("private", "public")


@frappe.whitelist(methods=["GET"])
def find_unused(storage: str, folder: str, start_after: str | None = None) -> dict:
	"""Look at one batch of objects. The page asks again until `next` is empty."""
	doc = get_checked_storage(storage)
	if folder not in FOLDERS:
		frappe.throw(_("Unknown folder."))
	objects = doc.get_bucket().list(get_site_folder(doc, folder), start_after or None, SCAN_SIZE)
	unused = get_unused(objects)
	return {
		"scanned": len(objects),
		"unused": [
			{"key": item.key, "size": item.size, "last_modified": item.last_modified} for item in unused
		],
		"next": objects[-1].key if len(objects) == SCAN_SIZE else None,
	}


@frappe.whitelist(methods=["POST"])
def delete_unused(storage: str, keys: str | list) -> int:
	"""Delete these objects, but check each one again. A File can have started to use it since the scan."""
	doc = get_checked_storage(storage)
	doc.ensure_enabled()
	keys = [str(key) for key in frappe.parse_json(keys)][:MAX_DELETE]
	site_folders = tuple(get_site_folder(doc, folder) for folder in FOLDERS)
	if not all(key.startswith(site_folders) for key in keys):
		frappe.throw(_("Only files in the folder of this site can be deleted."))
	bucket = doc.get_bucket()
	unused = get_unused(stat_existing(bucket, keys))
	for item in unused:
		bucket.remove(item.key)
	frappe.logger("filemoor").info(
		f"{frappe.session.user} deleted {len(unused)} unused objects from {storage}: {[i.key for i in unused]}"
	)
	return len(unused)


def get_checked_storage(name: str) -> FileMoorStorage:
	frappe.only_for("System Manager")
	return get_storage(name)


def get_site_folder(storage: FileMoorStorage, folder: str) -> str:
	path = f"{folder}/{frappe.local.site}/"
	return f"{storage.key_prefix}/{path}" if storage.key_prefix else path


def get_unused(objects: list[BucketObject]) -> list[BucketObject]:
	"""Two storages can share a bucket, so a key counts as used whichever storage the File names."""
	if not objects:
		return []
	keys = [item.key for item in objects]
	used = set(frappe.get_all("File", {"filemoor_key": ("in", keys)}, pluck="filemoor_key"))
	return [item for item in objects if item.key not in used and is_old(item)]


def is_old(item: BucketObject) -> bool:
	return (
		bool(item.last_modified) and datetime.now(UTC) - datetime.fromisoformat(item.last_modified) > MIN_AGE
	)


def stat_existing(bucket: Bucket, keys: list[str]) -> list[BucketObject]:
	objects = []
	for key in keys:
		try:
			objects.append(bucket.stat(key))
		except Exception as error:
			if getattr(error, "code", "") != "NoSuchKey":
				raise
	return objects
