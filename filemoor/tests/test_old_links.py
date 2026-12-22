import frappe
from werkzeug.exceptions import HTTPException
from werkzeug.test import EnvironBuilder
from werkzeug.wrappers import Request

from filemoor.filemoor.serving import OldLinkPage, redirect_old_private_link
from filemoor.tests.utils import StorageTestCase


class TestOldLinks(StorageTestCase):
	def move(self, file, storage):
		file = frappe.get_doc("File", file.name)
		file.filemoor_storage = storage
		return file.save()

	def test_public_link_after_a_move(self):
		file = self.make_file(is_private=0)
		old_url = file.file_url
		self.assertFalse(OldLinkPage(old_url).can_render())
		file = self.move(file, self.make_storage().name)
		page = OldLinkPage(old_url)
		self.assertTrue(page.can_render())
		self.assertEqual(page.render().headers["Location"], file.file_url)

		self.make_file("newer", is_private=0).db_set("file_url", old_url)
		self.assertFalse(OldLinkPage(old_url).can_render(), "a newer local file has this address")

	def test_private_link_after_a_move(self):
		file = self.make_file()
		old_url = file.file_url
		self.assertIsNone(self.request(old_url))
		file = self.move(file, self.make_storage().name)
		self.assertEqual(self.request(old_url), file.file_url)
		self.assertIsNone(self.request("/private/files/unknown.txt"))

	def test_storage_link_after_the_file_came_back(self):
		file = self.make_stored_file(self.make_storage())
		stored_url = file.file_url
		file = self.move(file, None)
		page = OldLinkPage(stored_url)
		self.assertTrue(page.can_render())
		self.assertEqual(page.render().headers["Location"], file.file_url)
		self.assertFalse(OldLinkPage(f"/file/{file.name}/other.txt").can_render())

	def request(self, path):
		"""Where the browser is sent, or None if Frappe answers."""
		previous = getattr(frappe.local, "request", None)
		frappe.local.request = Request(EnvironBuilder(path=path).get_environ())
		try:
			redirect_old_private_link()
		except HTTPException as answer:
			return answer.get_response().headers["Location"]
		finally:
			frappe.local.request = previous
