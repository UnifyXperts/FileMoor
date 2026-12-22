import frappe
from frappe import _


def before_uninstall() -> None:
	"""Stop while a bucket holds files. Without the app, the site has no way to open them."""
	count = frappe.db.count("File", {"filemoor_key": ("is", "set")})
	if not count:
		return
	frappe.throw(
		_(
			"{0} files of this site are in a storage, and nobody can open them without FileMoor. On the FileMoor page, click Move Files, and move them to This server. Then uninstall the app again."
		).format(count),
		title=_("Files Still in a Storage"),
	)
