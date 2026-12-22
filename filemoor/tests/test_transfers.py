import os

import frappe
from frappe.utils import get_files_path

from filemoor.tests.utils import StorageTestCase


def local_path(file) -> str:
	return get_files_path(file.file_url.split("/")[-1], is_private=file.is_private)


class TestNewFiles(StorageTestCase):
	def test_home_storage_takes_new_files(self):
		storage = self.make_storage(folders=[{"folder": "Home"}], key_prefix="/sites/erp/")
		file = self.make_file()
		self.assertEqual(file.filemoor_storage, storage.name)
		self.assertEqual(file.file_url, f"/file/{file.name}/{file.file_name}")
		self.assertTrue(file.filemoor_key.startswith(f"sites/erp/private/{frappe.local.site}/"))
		self.assert_in_bucket(file.filemoor_key)
		self.assertFalse(os.path.exists(get_files_path(file.file_name, is_private=1)))
		self.assertEqual(frappe.get_doc("File", file.name).get_content(), "hello")

	def test_folder_storage_wins_over_home(self):
		self.make_storage(folders=[{"folder": "Home"}])
		two = self.make_storage("Test Two", "filemoor-test-two", folders=[{"folder": "Home/Attachments"}])
		file = self.make_file(folder="Home/Attachments")
		self.assertEqual(file.filemoor_storage, two.name)
		self.assert_in_bucket(file.filemoor_key, self.other_bucket)

	def test_file_stays_local(self):
		storage = self.make_storage(
			folders=[{"folder": "Home"}], ignored_doctypes=[{"ignored_doctype": "User"}]
		)
		ignored = self.make_file(attached_to_doctype="User", attached_to_name="Administrator")
		self.assertFalse(ignored.filemoor_key)
		self.assertTrue(os.path.exists(local_path(ignored)))

		link = frappe.get_doc({"doctype": "File", "file_url": "https://example.com/a.pdf"}).insert()
		self.assertFalse(link.filemoor_key or link.filemoor_storage)

		storage.reload().update({"enabled": 0}).save()
		disabled = self.make_file("other")
		self.assertFalse(disabled.filemoor_key)

	def test_failed_upload_keeps_file_on_server(self):
		storage = self.make_storage(folders=[{"folder": "Home"}])
		storage.db_set("bucket_name", "filemoor-no-such-bucket")
		file = self.make_file()
		self.assertFalse(file.filemoor_key or file.filemoor_storage)
		self.assertTrue(os.path.exists(local_path(file)))

	def test_upload_keeps_local_file_that_another_file_uses(self):
		local = self.make_file("same content")
		stored = self.make_stored_file(self.make_storage(), "same content")
		self.assertTrue(stored.filemoor_key)
		self.assertTrue(os.path.exists(local_path(local)))

	def test_rollback_removes_object(self):
		file = self.make_stored_file(self.make_storage())
		self.assert_in_bucket(file.filemoor_key)
		frappe.db.commit()
		frappe.delete_doc("File", file.name)
		frappe.db.rollback()
		self.assert_in_bucket(file.filemoor_key)

		second = self.make_stored_file(frappe.get_doc("FileMoor Storage", file.filemoor_storage), "second")
		frappe.db.rollback()
		self.assert_not_in_bucket(second.filemoor_key)

		frappe.delete_doc("File", file.name)
		frappe.db.commit()
		self.assert_not_in_bucket(file.filemoor_key)
		frappe.delete_doc("FileMoor Storage", file.filemoor_storage)
		frappe.db.commit()


class TestMoves(StorageTestCase):
	def test_server_to_storage_and_back(self):
		todo = frappe.get_doc({"doctype": "User", "email": "moor@example.com", "first_name": "Moor"})
		todo.insert(ignore_permissions=True)
		file = self.make_file(attached_to_doctype="User", attached_to_name=todo.name)
		todo.db_set("user_image", file.file_url)
		path = local_path(file)

		file.filemoor_storage = self.make_storage().name
		file.save()
		self.assertTrue(os.path.exists(path), "the local file goes only after the commit")
		self.run_commit_callbacks()
		self.assertFalse(os.path.exists(path))
		self.assertEqual(todo.reload().user_image, file.file_url)
		key = file.filemoor_key
		self.assert_in_bucket(key)

		file = frappe.get_doc("File", file.name)
		file.filemoor_storage = None
		file.save()
		self.run_commit_callbacks()
		self.assert_not_in_bucket(key)
		self.assertFalse(file.filemoor_key)
		self.assertTrue(file.file_url.startswith("/private/files/"))
		self.assertTrue(file.content_hash)
		self.assertEqual(todo.reload().user_image, file.file_url)
		self.assertEqual(frappe.get_doc("File", file.name).get_content(), "hello")

	def test_storage_to_storage(self):
		file = self.make_stored_file(self.make_storage())
		old_key = file.filemoor_key
		file = frappe.get_doc("File", file.name)
		file.filemoor_storage = self.make_storage("Test Two", "filemoor-test-two").name
		file.save()
		self.run_commit_callbacks()
		self.assert_in_bucket(file.filemoor_key, self.other_bucket)
		self.assert_not_in_bucket(old_key)

	def test_two_storages_on_one_bucket(self):
		file = self.make_stored_file(self.make_storage())
		file = frappe.get_doc("File", file.name)
		file.filemoor_storage = self.make_storage("Same Bucket").name
		file.save()
		self.run_commit_callbacks()
		self.assert_in_bucket(file.filemoor_key)

	def test_visibility_change_moves_object_and_copies(self):
		for prefix in ("", "one", "one/two"):
			with self.subTest(prefix=prefix):
				storage = self.make_storage(
					f"Visibility {prefix}", key_prefix=prefix, public_base_url="https://cdn.example.com/"
				)
				file = self.make_stored_file(storage, is_private=0)
				old_key = file.filemoor_key
				self.assertEqual(file.file_url, f"https://cdn.example.com/{old_key}")
				copy = frappe.get_doc({"doctype": "File", "file_url": file.file_url}).insert()
				self.assertEqual(copy.filemoor_key, old_key)

				file = frappe.get_doc("File", file.name)
				file.is_private = 1
				file.save()
				self.run_commit_callbacks()
				start = "/".join(filter(None, (prefix, "private", frappe.local.site)))
				self.assertTrue(file.filemoor_key.startswith(start))
				self.assert_not_in_bucket(old_key)
				copy.reload()
				self.assertEqual(copy.is_private, 1)
				self.assertEqual(copy.filemoor_key, file.filemoor_key)
				self.assertEqual(copy.file_url, f"/file/{file.name}/{file.file_name}")

	def test_disabled_storage_is_read_only(self):
		storage = self.make_storage()
		file = self.make_stored_file(storage)
		storage.reload().update({"enabled": 0}).save()
		file = frappe.get_doc("File", file.name)
		self.assertEqual(file.get_content(), "hello")
		self.assertRaises(frappe.ValidationError, frappe.delete_doc, "File", file.name)
		file.filemoor_storage = None
		self.assertRaises(frappe.ValidationError, file.save)

	def test_failed_move_keeps_file(self):
		file = self.make_stored_file(self.make_storage())
		broken = self.make_storage("Broken")
		broken.db_set("bucket_name", "filemoor-no-such-bucket")
		file = frappe.get_doc("File", file.name)
		file.filemoor_storage = broken.name
		self.assertRaises(frappe.ValidationError, file.save)
		self.assert_in_bucket(file.get_doc_before_save().filemoor_key)
