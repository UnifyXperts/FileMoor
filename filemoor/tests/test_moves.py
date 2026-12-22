import os

import frappe
from frappe.utils import add_days, get_files_path, now_datetime

from filemoor.filemoor.doctype.filemoor_move import filemoor_move as moves
from filemoor.tests.utils import StorageTestCase


class TestMove(StorageTestCase):
	"""A move commits after each file, so these tests delete what they made."""

	def setUp(self):
		super().setUp()
		self.folder = frappe.get_doc(
			{"doctype": "File", "is_folder": 1, "folder": "Home", "file_name": frappe.generate_hash(length=8)}
		).insert()

	def tearDown(self):
		frappe.db.rollback()
		for name in frappe.get_all(moves.MOVE, pluck="name"):
			frappe.delete_doc(moves.MOVE, name, force=True)
		for storage in frappe.get_all("FileMoor Storage", pluck="name"):
			frappe.db.set_value("FileMoor Storage", storage, {"enabled": 1, "archive_storage": None})
			frappe.clear_document_cache("FileMoor Storage", storage)
		for name in frappe.get_all(
			"File", {"folder": ("like", f"{self.folder.name}%"), "is_folder": 0}, pluck="name"
		):
			frappe.db.set_value("File", name, "attached_to_name", None)
			frappe.delete_doc("File", name, force=True)
		frappe.db.delete("File", {"name": ("like", f"{self.folder.name}%")})
		for storage in frappe.get_all("FileMoor Storage", pluck="name"):
			frappe.delete_doc("FileMoor Storage", storage)
		frappe.db.commit()
		super().tearDown()

	def start(self, **values):
		name = moves.start_move({"folder": self.folder.name, **values})
		return self.run_job(name)

	def run_job(self, name):
		job = frappe.db.get_value(moves.MOVE, name, "job")
		# Drops the queued job. A worker would run it at the same time as this test.
		frappe.db.after_commit.reset()
		frappe.db.commit()
		moves.run_move(name, job)
		return frappe.get_doc(moves.MOVE, name)

	def make_files(self, count, **values):
		return [
			self.make_file(f"content {index}", folder=self.folder.name, **values) for index in range(count)
		]

	def test_moves_there_and_back(self):
		storage = self.make_storage()
		files = self.make_files(3)
		paths = [get_files_path(file.file_name, is_private=1) for file in files]
		move = self.start(to_storage=storage.name)
		self.assertEqual((move.status, move.total, move.moved, move.failed), ("Done", 3, 3, 0))
		for file, path in zip(files, paths, strict=True):
			file.reload()
			self.assertEqual(file.filemoor_storage, storage.name)
			self.assertFalse(os.path.exists(path))

		move = self.start(from_storage=storage.name)
		self.assertEqual((move.status, move.moved), ("Done", 3))
		self.assertEqual(frappe.get_doc("File", files[0].name).get_content(), "content 0")
		self.assertFalse(frappe.db.get_value("File", files[0].name, "filemoor_key"))

	def test_files_with_one_path_move_together(self):
		file = self.make_file("shared", folder=self.folder.name)
		copy = frappe.copy_doc(file).insert()
		self.assertEqual(copy.file_url, file.file_url)
		move = self.start(to_storage=self.make_storage().name)
		self.assertEqual((move.total, move.moved, move.failed), (2, 2, 0))
		self.assertEqual(copy.reload().filemoor_key, file.reload().filemoor_key)

	def test_one_bad_file_does_not_stop_the_rest(self):
		files = self.make_files(3)
		os.remove(get_files_path(files[1].file_name, is_private=1))
		move = self.start(to_storage=self.make_storage().name)
		self.assertEqual((move.status, move.moved, move.failed), ("Done", 2, 1))
		self.assertIn(files[1].name, move.errors)

	def test_storage_that_is_down_ends_the_move(self):
		storage = self.make_storage()
		files = self.make_files(moves.MAX_FAILURES_IN_A_ROW + 2)
		storage.db_set("bucket_name", "filemoor-no-such-bucket")
		move = self.start(to_storage=storage.name)
		self.assertEqual((move.status, move.failed), ("Failed", moves.MAX_FAILURES_IN_A_ROW))
		self.assertTrue(os.path.exists(get_files_path(files[0].file_name, is_private=1)))

	def test_stop_and_resume(self):
		self.make_files(2)
		storage = self.make_storage()
		name = moves.start_move({"folder": self.folder.name, "to_storage": storage.name})
		frappe.db.set_value(moves.MOVE, name, "status", "Stopping")
		self.assertEqual(self.run_job(name).status, "Stopped")

		name = moves.start_move({"folder": self.folder.name, "to_storage": storage.name})
		old_job = frappe.db.get_value(moves.MOVE, name, "job")
		frappe.db.set_value(moves.MOVE, name, {"status": "Running", "job": "lost"})
		moves.run_move(name, old_job)
		self.assertEqual(frappe.db.get_value(moves.MOVE, name, "moved"), 0, "an old job must not run")
		self.assertEqual(self.run_job(name).moved, 2)

	def test_filters(self):
		self.make_files(1)
		old = self.make_file("old", folder=self.folder.name)
		old.db_set("creation", add_days(now_datetime(), -40))
		self.make_file("user", folder=self.folder.name, attached_to_doctype="User", attached_to_name="Guest")
		storage = self.make_storage(ignored_doctypes=[{"ignored_doctype": "User"}])
		other = self.make_storage("Test Two", "filemoor-test-two")
		values = {"folder": self.folder.name, "to_storage": other.name}
		self.assertEqual(moves.count_files(values), 3)
		self.assertEqual(moves.count_files({**values, "to_storage": storage.name}), 2)
		self.assertEqual(moves.count_files({**values, "older_than_days": 30}), 1)
		self.assertEqual(moves.count_files({**values, "file_doctype": "User"}), 1)

	def test_archive(self):
		archive = self.make_storage("Archive", "filemoor-test-two")
		storage = self.make_storage(archive_after_days=30, archive_storage=archive.name)
		old, new = (self.make_stored_file(storage, folder=self.folder.name) for _index in range(2))
		old.db_set("creation", add_days(now_datetime(), -31))
		moves.archive_old_files()
		[name] = frappe.get_all(moves.MOVE, {"from_storage": storage.name}, pluck="name")
		moves.archive_old_files()
		self.assertEqual(frappe.db.count(moves.MOVE), 1, "one move at a time")
		self.assertEqual(self.run_job(name).moved, 1)
		self.assertEqual(old.reload().filemoor_storage, archive.name)
		self.assertEqual(new.reload().filemoor_storage, storage.name)

	def test_rejects_wrong_moves(self):
		storage = self.make_storage()
		self.make_files(1)
		same = {"from_storage": storage.name, "to_storage": storage.name}
		self.assertRaises(frappe.ValidationError, moves.start_move, same)
		self.assertRaises(frappe.ValidationError, moves.start_move, {"from_storage": storage.name})
		storage.reload().update({"enabled": 0}).save()
		self.assertRaises(frappe.ValidationError, moves.start_move, {"to_storage": storage.name})
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, moves.start_move, {"to_storage": storage.name})
		self.assertRaises(frappe.PermissionError, moves.count_files, {"to_storage": storage.name})
		frappe.set_user("Administrator")
