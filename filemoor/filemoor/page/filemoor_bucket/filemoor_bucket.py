import frappe

from filemoor.filemoor.doctype.filemoor_storage.filemoor_storage import get_storage

PAGE_SIZE = 100
FILE_FIELDS = ["name", "file_name", "filemoor_key", "attached_to_doctype", "attached_to_name"]
FOLDERS = ("private", "public")


@frappe.whitelist(methods=["GET"])
def get_objects(storage: str, folder: str | None = None, start_after: str | None = None) -> dict:
	"""One page of the objects in a storage, each with a File record that uses it."""
	frappe.only_for("System Manager")
	doc = get_storage(storage)
	prefix = f"{doc.key_prefix}/" if doc.key_prefix else ""
	if folder in FOLDERS:
		prefix += f"{folder}/"
	objects = doc.get_bucket().list(prefix, start_after or None, PAGE_SIZE + 1)
	page = objects[:PAGE_SIZE]
	files = get_files_by_key(storage, [item.key for item in page])
	return {
		"objects": [
			{
				"key": item.key,
				"size": item.size,
				"last_modified": item.last_modified,
				"file": files.get(item.key),
			}
			for item in page
		],
		"has_more": len(objects) > PAGE_SIZE,
	}


def get_files_by_key(storage: str, keys: list[str]) -> dict[str, dict]:
	if not keys:
		return {}
	rows = frappe.get_all("File", {"filemoor_storage": storage, "filemoor_key": ("in", keys)}, FILE_FIELDS)
	return {row.filemoor_key: row for row in rows}
