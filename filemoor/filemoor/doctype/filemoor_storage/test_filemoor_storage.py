import frappe

from filemoor.filemoor.page.filemoor_bucket.filemoor_bucket import get_objects
from filemoor.tests.utils import StorageTestCase


class TestFileMoorStorage(StorageTestCase):
	def test_rejects_bad_settings(self):
		for values in (
			{"bucket": "filemoor-no-such-bucket"},
			{"provider": "Amazon S3", "region": "auto"},
			{"provider": "Cloudflare R2", "public_base_url": "https://files.example.com"},
			{"endpoint": ""},
			{"public_base_url": "cdn.example.com"},
			{"key_prefix": "../other"},
			{"use_presigned_urls": 1, "presigned_url_expiration": 604801},
		):
			with self.subTest(values=values):
				self.assertRaises(frappe.ValidationError, self.make_storage, **values)

	def test_folder_belongs_to_one_storage(self):
		self.make_storage(folders=[{"folder": "Home"}])
		self.assertRaises(frappe.ValidationError, self.make_storage, "Test Two", folders=[{"folder": "Home"}])

	def test_cannot_delete_storage_with_files(self):
		storage = self.make_storage()
		self.make_stored_file(storage)
		self.assertRaises(frappe.ValidationError, storage.delete)

	def test_rename_keeps_files(self):
		storage = self.make_storage()
		file = self.make_stored_file(storage)
		frappe.rename_doc("FileMoor Storage", storage.name, "Renamed", show_alert=False)
		file = frappe.get_doc("File", file.name)
		self.assertEqual(file.filemoor_storage, "Renamed")
		self.assertEqual(file.get_content(), "hello")

	def test_bucket_files_page(self):
		storage = self.make_storage(key_prefix=frappe.generate_hash(length=8))
		file = self.make_stored_file(storage)
		result = get_objects(storage.name)
		self.assertEqual(
			[(row["key"], row["file"]["name"]) for row in result["objects"]], [(file.filemoor_key, file.name)]
		)
		self.assertFalse(result["has_more"])
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, get_objects, storage.name)
