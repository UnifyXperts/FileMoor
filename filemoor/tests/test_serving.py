from urllib.parse import parse_qs, urlsplit

import frappe
from frappe.utils import set_request
from frappe.website.serve import get_response

from filemoor.tests.utils import StorageTestCase


class TestServing(StorageTestCase):
	def get(self, url, user="Administrator", **query):
		frappe.set_user(user)
		set_request(method="GET", path=url)
		frappe.local.form_dict = frappe._dict(query)
		response = get_response()
		frappe.set_user("Administrator")
		return response

	def test_private_file_needs_access(self):
		file = self.make_stored_file(self.make_storage())
		response = self.get(file.file_url)
		self.assertEqual((response.status_code, response.get_data()), (200, b"hello"))
		self.assertTrue(response.headers["Content-Disposition"].startswith("inline"))
		self.assertEqual(self.get(file.file_url, "Guest").status_code, 403)
		download = self.get(file.file_url, download="1")
		self.assertTrue(download.headers["Content-Disposition"].startswith("attachment"))

	def test_public_file_is_cached_until_deleted(self):
		file = self.make_stored_file(self.make_storage(), is_private=0)
		self.assertEqual(self.get(file.file_url, "Guest").get_data(), b"hello")
		self.bucket.remove(file.filemoor_key)
		self.assertEqual(self.get(file.file_url, "Guest").get_data(), b"hello")
		frappe.delete_doc("File", file.name)
		self.run_commit_callbacks()
		self.assertEqual(self.get(file.file_url, "Guest").status_code, 404)

	def test_missing_object_and_unknown_url(self):
		file = self.make_stored_file(self.make_storage())
		self.bucket.remove(file.filemoor_key)
		self.assertEqual(self.get(file.file_url).status_code, 404)
		self.assertEqual(self.get("/file/nothing/here.txt").status_code, 404)

	def test_large_file_is_streamed(self):
		content = "x" * 50_000
		file = self.make_stored_file(self.make_storage(stream_chunk_size=8192), content)
		response = self.get(file.file_url)
		self.assertEqual(response.headers["Content-Length"], "50000")
		self.assertEqual(b"".join(response.response), content.encode())

	def test_html_is_never_shown_on_this_site(self):
		file = self.make_stored_file(self.make_storage(), "<script></script>", file_name="page.html")
		response = self.get(file.file_url)
		self.assertTrue(response.headers["Content-Disposition"].startswith("attachment"))

	def test_presigned_url_by_type(self):
		storage = self.make_storage(use_presigned_urls=1, presigned_mimetypes="video/")
		self.assertEqual(self.get(self.make_stored_file(storage).file_url).status_code, 200)
		video = self.make_stored_file(storage, "movie", file_name="my film.mp4")
		response = self.get(video.file_url, download="1")
		self.assertEqual(response.status_code, 302)
		query = parse_qs(urlsplit(response.headers["Location"]).query)
		self.assertEqual(
			query["response-content-disposition"], ["attachment; filename*=UTF-8''my%20film.mp4"]
		)
		self.assertEqual(self.get(video.file_url, "Guest").status_code, 403)

	def test_old_link_opens_after_url_change(self):
		storage = self.make_storage(public_base_url="https://cdn.example.com")
		file = self.make_stored_file(storage)
		old_url = file.file_url
		file = frappe.get_doc("File", file.name)
		file.is_private = 0
		file.save()
		self.assertTrue(file.file_url.startswith("https://cdn.example.com/public/"))
		self.assertEqual(self.get(old_url, "Guest").get_data(), b"hello")
