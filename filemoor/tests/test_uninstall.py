import frappe

from filemoor.tests.utils import StorageTestCase
from filemoor.uninstall import before_uninstall


class TestUninstall(StorageTestCase):
	def test_stops_while_a_bucket_holds_files(self):
		file = self.make_stored_file(self.make_storage())
		with self.assertRaisesRegex(frappe.ValidationError, "Move Files"):
			before_uninstall()

		file = frappe.get_doc("File", file.name)
		file.filemoor_storage = None
		file.save()
		before_uninstall()

	def test_the_hook_is_set(self):
		self.assertEqual(
			frappe.get_hooks("before_uninstall", app_name="filemoor"),
			["filemoor.uninstall.before_uninstall"],
		)
