import frappe
import requests

from filemoor.filemoor.direct_upload import finish_upload, start_upload
from filemoor.filemoor.stored_file import FinishedUpload
from filemoor.tests.utils import StorageTestCase


class TestDirectUpload(StorageTestCase):
	def setUp(self):
		super().setUp()
		self.storage = self.make_storage(folders=[{"folder": "Home"}], direct_uploads=1)

	def send(self, content=b"large file", size=None, **values):
		started = start_upload("Drawing.pdf", size or len(content), **values)
		requests.put(started["url"], data=content, timeout=10).raise_for_status()
		return started["upload"]

	def test_upload(self):
		upload = self.send(doctype="User", docname="Administrator")
		file = frappe.get_doc("File", finish_upload(upload)["name"])
		self.assertEqual((file.is_private, file.file_size, file.folder), (1, 10, "Home/Attachments"))
		self.assertEqual((file.attached_to_doctype, file.attached_to_name), ("User", "Administrator"))
		self.assertEqual(file.file_url, f"/file/{file.name}/Drawing.pdf")
		self.assert_in_bucket(file.filemoor_key, content=b"large file")
		self.assertRaises(frappe.ValidationError, finish_upload, upload)

	def test_rejects_wrong_uploads(self):
		limit = self.storage.direct_upload_limit * 1024 * 1024
		self.assertRaises(frappe.ValidationError, start_upload, "a.pdf", limit + 1)
		self.assertRaises(frappe.ValidationError, start_upload, "a.pdf", 0)
		self.assertRaises(frappe.ValidationError, finish_upload, self.send(size=5))
		self.storage.reload().update({"direct_uploads": 0}).save()
		self.assertRaises(frappe.ValidationError, start_upload, "a.pdf", 10)

	def test_other_users(self):
		user = frappe.get_doc({"doctype": "User", "email": "moor@example.com", "first_name": "Moor"})
		user.append("roles", {"role": "Desk User"})
		user.insert(ignore_permissions=True)
		upload = self.send()
		frappe.set_user(user.name)
		self.assertRaises(frappe.ValidationError, finish_upload, upload)
		self.assertRaises(
			frappe.PermissionError,
			start_upload,
			"a.pdf",
			10,
			doctype="System Settings",
			docname="System Settings",
		)
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, start_upload, "a.pdf", 10)

	def test_request_cannot_name_a_key(self):
		secret = self.make_stored_file(self.storage, "secret")
		values = {"storage": self.storage.name, "key": secret.filemoor_key, "size": 6}
		self.assertFalse(isinstance(values, FinishedUpload))
		file = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": "a.txt",
				"content": "mine",
				"filemoor_key": secret.filemoor_key,
				"flags": {"filemoor_upload": values},
			}
		).insert()
		self.assertNotEqual(file.filemoor_key, secret.filemoor_key)
