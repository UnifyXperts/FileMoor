import json

import frappe

from filemoor.filemoor import setup
from filemoor.filemoor.providers import get_aws_endpoint
from filemoor.tests.utils import ENDPOINT, KEYS, StorageTestCase


class TestSetup(StorageTestCase):
	def setUp(self):
		super().setUp()
		self.values = {
			"title": "New Storage",
			"provider": "MinIO",
			"endpoint": f"http://{ENDPOINT}/filemoor-test-one",
			"secure": 0,
			"region": "us-east-1",
			"bucket_name": "filemoor-test-one",
			**KEYS,
		}

	def test_setup_from_first_visit_to_first_file(self):
		self.assertTrue(setup.check_storage(frappe.as_json(self.values))["passed"])
		name = setup.save_storage(frappe.as_json(self.values))
		self.assertFalse(frappe.db.get_value("FileMoor Storage", name, "enabled"))
		setup.save_storage({**self.values, "secret_key": "", "folders": ["Home"]}, name)
		self.assertFalse(self.make_file().filemoor_key, "An unfinished storage must not take files")

		self.assertTrue(setup.finish_setup(name)["passed"])
		self.assertTrue(self.make_file().filemoor_key)
		card = next(card for card in setup.get_overview()["storages"] if card["name"] == name)
		self.assertEqual((card["files"], card["enabled"], card["last_check"]), (1, 1, "Passed"))

	def test_saves_each_choice(self):
		name = setup.save_storage(self.values)
		other = self.make_storage("Archive").name
		for choice in (
			{"folders": ["Home"]},
			{"folders": ["Home/Attachments"]},
			{"folders": []},
			{"ignored_doctypes": ["User"]},
			{"ignored_doctypes": []},
			{"use_presigned_urls": 1, "presigned_mimetypes": "video/\naudio/"},
			{"use_presigned_urls": 1, "presigned_mimetypes": ""},
			{"use_presigned_urls": 0},
			{"public_base_url": "https://files.example.com"},
			{"public_base_url": ""},
			{"key_prefix": "sites/one"},
			{"daily_check": 1, "alert_emails": "ops@example.com"},
			{"backup_frequency": "Weekly", "backups_to_keep": 3, "backup_files": 1},
			{"backup_frequency": ""},
			{"archive_after_days": 90, "archive_storage": other},
			{"archive_after_days": 0, "archive_storage": ""},
			{"direct_uploads": 1, "direct_upload_limit": 500},
		):
			with self.subTest(choice=choice):
				setup.save_storage(choice, name)
				saved = setup.get_storage_values(name)["values"]
				self.assertEqual(
					{field: saved[field] or type(value)() for field, value in choice.items()}, choice
				)
		self.assertEqual(setup.save_storage({"title": "Renamed"}, name), "Renamed")

	def test_secret_never_reaches_the_browser(self):
		name = setup.save_storage(self.values)
		data = setup.get_storage_values(name)
		self.assertTrue(data["has_secret"])
		self.assertNotIn(KEYS["secret_key"], frappe.as_json([data, setup.get_overview()]))

	def test_page_cannot_write_other_fields(self):
		name = setup.save_storage({**self.values, "enabled": 1, "setup_complete": 1, "owner": "Guest"})
		self.assertEqual(
			frappe.db.get_value("FileMoor Storage", name, ["enabled", "setup_complete", "owner"]),
			(0, 0, "Administrator"),
		)
		self.assertRaises(frappe.ValidationError, setup.set_enabled, name, 1)

	def test_failed_check_says_what_is_wrong(self):
		for change, failed_step, text in (
			({"bucket_name": "filemoor-no-such-bucket"}, 0, "filemoor-no-such-bucket"),
			({"access_key": ""}, 0, "Access Key"),
			({"endpoint": "127.0.0.1:9"}, 0, "No answer"),
		):
			with self.subTest(change=change):
				result = setup.check_storage({**self.values, **change})
				self.assertFalse(result["passed"])
				step = result["results"][failed_step]
				self.assertEqual(step["status"], "fail")
				self.assertIn(text, step["message"])
				self.assertTrue(
					all(row["status"] == "skipped" for row in result["results"][failed_step + 1 :])
				)

	def test_check_finds_wrong_public_access(self):
		direct_url = setup.get_policies(self.values)["direct_url"]
		values = {**self.values, "public_base_url": direct_url}
		self.addCleanup(self.bucket.client.delete_bucket_policy, self.bucket.name)

		closed = setup.check_storage(values)
		self.assertEqual([row["status"] for row in closed["results"]], ["ok", "ok", "ok", "ok", "fail", "ok"])

		self.set_policy(json.loads(setup.get_policies(values)["policies"]["public"]))
		self.assertTrue(setup.check_storage(values)["passed"])

		policy = json.loads(setup.get_policies(values)["policies"]["public"])
		policy["Statement"][0]["Resource"] = f"arn:aws:s3:::{self.bucket.name}/*"
		self.set_policy(policy)
		too_open = setup.check_storage(values)
		self.assertEqual(too_open["results"][3]["status"], "fail")
		self.assertFalse([item for item in self.bucket.list("", None, 1000) if "filemoor-check" in item.key])

	def set_policy(self, policy):
		self.bucket.client.set_bucket_policy(self.bucket.name, json.dumps(policy))

	def test_failed_finish_leaves_storage_off(self):
		name = setup.save_storage({**self.values, "bucket_name": "filemoor-no-such-bucket"})
		self.assertFalse(setup.finish_setup(name)["passed"])
		self.assertEqual(
			frappe.db.get_value("FileMoor Storage", name, ["enabled", "last_check"]), (0, "Failed")
		)

	def test_aws_address_and_policies(self):
		values = {**self.values, "provider": "Amazon S3", "region": "eu-west-1", "key_prefix": "erp"}
		result = setup.get_policies(values)
		self.assertEqual(result["direct_url"], "https://filemoor-test-one.s3.eu-west-1.amazonaws.com")
		self.assertEqual(get_aws_endpoint("cn-north-1"), "s3.cn-north-1.amazonaws.com.cn")
		access = json.loads(result["policies"]["access"])["Statement"]
		self.assertEqual(
			[statement["Resource"] for statement in access],
			["arn:aws:s3:::filemoor-test-one", "arn:aws:s3:::filemoor-test-one/erp/*"],
		)
		public = json.loads(result["policies"]["public"])["Statement"][0]
		self.assertEqual(public["Resource"], "arn:aws:s3:::filemoor-test-one/erp/public/*")

	def test_only_system_managers(self):
		frappe.set_user("Guest")
		for method, args in (
			(setup.get_overview, ()),
			(setup.get_storage_values, ()),
			(setup.get_policies, (self.values,)),
			(setup.check_storage, (self.values,)),
			(setup.save_storage, (self.values,)),
			(setup.finish_setup, ("any",)),
			(setup.set_enabled, ("any", 1)),
		):
			with self.subTest(method=method.__name__):
				self.assertRaises(frappe.PermissionError, method, *args)
