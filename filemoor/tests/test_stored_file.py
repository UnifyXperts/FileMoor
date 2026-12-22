import io
import os
import zipfile

import frappe
from frappe.utils import get_files_path

from filemoor.tests.utils import StorageTestCase


class TestStoredFile(StorageTestCase):
	def test_caller_cannot_choose_the_key(self):
		storage = self.make_storage()
		self.bucket.put("secret.txt", io.BytesIO(b"secret"), 6, "text/plain")
		file = self.make_stored_file(storage, filemoor_key="secret.txt")
		self.assertNotEqual(file.filemoor_key, "secret.txt")

		key = file.filemoor_key
		file = frappe.get_doc("File", file.name)
		file.update({"filemoor_key": "secret.txt", "file_url": "/files/other.txt"}).save()
		self.assertEqual(file.filemoor_key, key)
		self.assertEqual(file.file_url, f"/file/{file.name}/{file.file_name}")

	def test_copy_of_private_file_needs_access(self):
		file = self.make_stored_file(self.make_storage())
		user = frappe.get_doc(
			{"doctype": "User", "email": "other@example.com", "first_name": "Other", "send_welcome_email": 0}
		)
		user.append("roles", {"role": "Desk User"})
		user.insert(ignore_permissions=True)
		frappe.set_user(user.name)
		copy = frappe.get_doc({"doctype": "File", "file_url": file.file_url})
		self.assertRaises(frappe.PermissionError, copy.insert)

	def test_object_stays_until_last_copy_is_deleted(self):
		file = self.make_stored_file(self.make_storage())
		amended = frappe.get_doc(
			{"doctype": "File", "file_url": file.file_url, "file_name": file.file_name}
		).insert()
		attached = file.create_attachment_copy("User", "Administrator")
		for copy in (amended, attached):
			self.assertEqual(copy.filemoor_key, file.filemoor_key)
			self.assertEqual(copy.is_private, 1)

		frappe.delete_doc("File", file.name)
		self.run_commit_callbacks()
		self.assertEqual(frappe.get_doc("File", amended.name).get_content(), "hello")
		for copy in (amended, attached):
			frappe.delete_doc("File", copy.name)
		self.run_commit_callbacks()
		self.assert_not_in_bucket(file.filemoor_key)

	def test_delete_file_and_storage_together(self):
		storage = self.make_storage()
		file = self.make_stored_file(storage)
		frappe.delete_doc("File", file.name)
		frappe.delete_doc("FileMoor Storage", storage.name)
		self.run_commit_callbacks()
		self.assert_not_in_bucket(file.filemoor_key)

	def test_delete_keeps_unrelated_local_file(self):
		file = self.make_stored_file(self.make_storage())
		path = get_files_path(file.file_name, is_private=1)
		with open(path, "w") as unrelated:
			unrelated.write("not yours")
		self.addCleanup(os.remove, path)
		frappe.delete_doc("File", file.name)
		self.run_commit_callbacks()
		self.assertTrue(os.path.exists(path))

	def test_content_type_matches_local_files(self):
		storage = self.make_storage()
		binary = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
		self.assertEqual(
			frappe.get_doc(
				"File", self.make_stored_file(storage, binary, file_name="a.png").name
			).get_content(),
			binary,
		)

	def test_unzip_and_full_path(self):
		buffer = io.BytesIO()
		with zipfile.ZipFile(buffer, "w") as archive:
			archive.writestr("inside.txt", "from the zip")
		file = self.make_stored_file(self.make_storage(), buffer.getvalue(), file_name="pack.zip")
		file = frappe.get_doc("File", file.name)
		path = file.get_full_path()
		self.assertTrue(os.path.exists(path))
		children = file.unzip()
		contents = [frappe.get_doc("File", child.name).get_content() for child in children]
		self.assertEqual(contents, ["from the zip"])
		del file
		self.assertFalse(os.path.exists(path), "the temporary copy goes with the document")
