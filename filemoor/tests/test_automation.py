import io

import frappe
from frappe.utils import add_days, now_datetime

from filemoor.filemoor import backups, health, unused
from filemoor.filemoor.report.filemoor_usage.filemoor_usage import execute
from filemoor.tests.utils import StorageTestCase


class TestSettings(StorageTestCase):
	def test_rejects_bad_automation(self):
		for values in (
			{"alert_emails": "not an address"},
			{"backup_frequency": "Daily", "backups_to_keep": 0},
			{"archive_after_days": 30},
			{"direct_uploads": 1, "direct_upload_limit": 5001},
		):
			with self.subTest(values=values):
				self.assertRaises(frappe.ValidationError, self.make_storage, **values)

	def test_archives_cannot_go_in_a_circle(self):
		one = self.make_storage()
		two = self.make_storage("Test Two", archive_after_days=1, archive_storage=one.name)
		one.update({"archive_after_days": 1, "archive_storage": two.name})
		self.assertRaises(frappe.ValidationError, one.save)


class TestHealth(StorageTestCase):
	def test_alerts_only_when_a_check_fails(self):
		storage = self.make_storage(daily_check=1)
		self.make_storage("Not Checked")
		health.check_storages()
		self.assertEqual(self.get_state(storage), ("Passed", 0))
		self.assertFalse(frappe.db.get_value("FileMoor Storage", "Not Checked", "last_check"))

		storage.db_set("bucket_name", "filemoor-no-such-bucket")
		health.check_storages()
		status, alerts = self.get_state(storage)
		self.assertEqual(status, "Failed")
		self.assertGreater(alerts, 0)

	def get_state(self, storage):
		return (
			frappe.db.get_value("FileMoor Storage", storage.name, "last_check"),
			frappe.db.count("Notification Log", {"document_name": storage.name}),
		)


class TestUnused(StorageTestCase):
	def setUp(self):
		super().setUp()
		self.storage = self.make_storage(key_prefix=frappe.generate_hash(length=8))
		self.used = self.make_stored_file(self.storage)
		self.folder = f"{self.storage.key_prefix}/private/{frappe.local.site}/"
		self.orphan = self.put(f"{self.folder}orphan.txt")
		self.foreign = self.put(f"{self.storage.key_prefix}/private/other.site/orphan.txt")

	def put(self, key):
		self.bucket.put(key, io.BytesIO(b"x"), 1, "text/plain")
		return key

	def find(self):
		return [item["key"] for item in unused.find_unused(self.storage.name, "private")["unused"]]

	def test_finds_and_deletes_only_unused_files_of_this_site(self):
		self.assertEqual(self.find(), [], "a new object can belong to a running upload")
		self.assertEqual(unused.delete_unused(self.storage.name, [self.orphan]), 0)
		with self.freeze_time(add_days(now_datetime(), 3)):
			self.assertEqual(self.find(), [self.orphan])
			keys = [self.orphan, self.used.filemoor_key, f"{self.folder}gone.txt"]
			self.assertEqual(unused.delete_unused(self.storage.name, keys), 1)
			for key in (self.foreign, f"{self.folder}../other.site/orphan.txt", "secret.txt"):
				if not key.startswith(self.folder):
					self.assertRaises(frappe.ValidationError, unused.delete_unused, self.storage.name, [key])
		self.assert_not_in_bucket(self.orphan)
		self.assert_in_bucket(self.used.filemoor_key)
		self.assert_in_bucket(self.foreign, content=b"x")

	def test_needs_system_manager(self):
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, unused.find_unused, self.storage.name, "private")
		self.assertRaises(frappe.PermissionError, unused.delete_unused, self.storage.name, [self.orphan])


class TestBackups(StorageTestCase):
	def setUp(self):
		super().setUp()
		self.storage = self.make_storage(
			key_prefix=frappe.generate_hash(length=8), backup_frequency="Daily", backups_to_keep=2
		)

	def test_backup_and_retention(self):
		folder = backups.get_backup_folder(self.storage)
		for name in ("20200101_000000", "20200102_000000", "not-a-backup"):
			self.bucket.put(f"{folder}{name}/file.sql.gz", io.BytesIO(b"x"), 1, "application/gzip")
		backups.back_up(self.storage.name)
		self.assertEqual(self.storage.reload().last_backup, "Done")

		newest, oldest = backups.get_backups(self.storage.name)
		self.assertEqual(oldest["name"], "20200102_000000")
		names = [file["name"] for file in newest["files"]]
		self.assertTrue(any("database" in name for name in names))
		self.assertTrue(any("site_config" in name for name in names))
		self.assertEqual(self.bucket.read(f"{folder}not-a-backup/file.sql.gz"), b"x")

		link = backups.get_download_link(self.storage.name, newest["name"], names[0])
		self.assertIn(names[0], link)
		self.assertRaises(
			frappe.ValidationError, backups.get_download_link, self.storage.name, newest["name"], "../x"
		)

	def test_failed_backup_alerts(self):
		self.storage.db_set("bucket_name", "filemoor-no-such-bucket")
		backups.back_up(self.storage.name)
		self.assertEqual(self.storage.reload().last_backup, "Failed")
		self.assertTrue(frappe.db.exists("Notification Log", {"document_name": self.storage.name}))

	def test_needs_system_manager(self):
		frappe.set_user("Guest")
		self.assertRaises(frappe.PermissionError, backups.get_backups, self.storage.name)
		self.assertRaises(frappe.PermissionError, backups.back_up_now, self.storage.name)
		self.assertRaises(frappe.PermissionError, backups.get_download_link, self.storage.name, "a", "b")


class TestUsageReport(StorageTestCase):
	def test_groups_by_storage_and_doctype(self):
		storage = self.make_storage()
		new, old = (
			self.make_stored_file(storage, "x" * 1000, attached_to_doctype="User", attached_to_name="Guest")
			for _index in range(2)
		)
		self.assertTrue(new.filemoor_key)
		old.db_set("creation", add_days(now_datetime(), -100))
		_columns, rows = execute({"storage": storage.name})
		[row] = rows
		self.assertEqual((row.storage, row.attached_to, row.files), (storage.name, "User", 2))
		self.assertAlmostEqual(row.size, 2 * row.last_30_days)
		self.assertAlmostEqual(row.size, row.last_365_days)
		self.make_file("local")
		self.assertIn("This Server", [row.storage for row in execute()[1]])
