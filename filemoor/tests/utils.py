import os
import unittest

import frappe
from frappe.tests import IntegrationTestCase
from minio.error import S3Error

from filemoor.filemoor.bucket import Bucket

ENDPOINT = os.environ.get("FILEMOOR_TEST_S3")
KEYS = {"access_key": "testing", "secret_key": "testing123"}


def make_bucket(name: str) -> Bucket:
	bucket = Bucket(endpoint=ENDPOINT, name=name, region="us-east-1", secure=False, **KEYS)
	if not bucket.exists():
		bucket.client.make_bucket(bucket_name=name)
	return bucket


@unittest.skipUnless(ENDPOINT, "Set FILEMOOR_TEST_S3 to the host and port of an S3 server")
class StorageTestCase(IntegrationTestCase):
	def setUp(self):
		self.bucket = make_bucket("filemoor-test-one")
		self.other_bucket = make_bucket("filemoor-test-two")

	def tearDown(self):
		frappe.set_user("Administrator")
		frappe.db.rollback()

	def make_storage(self, title="Test One", bucket="filemoor-test-one", **values):
		return frappe.get_doc(
			{
				"doctype": "FileMoor Storage",
				"title": title,
				"provider": "Other",
				"endpoint": ENDPOINT,
				"secure": 0,
				"region": "us-east-1",
				"bucket_name": bucket,
				**KEYS,
				**values,
			}
		).insert()

	def make_file(self, content="hello", **values):
		values = {"file_name": f"{frappe.generate_hash(length=8)}.txt", "is_private": 1, **values}
		return frappe.get_doc({"doctype": "File", "content": content, **values}).insert()

	def make_stored_file(self, storage, content="hello", **values):
		return self.make_file(content, filemoor_storage=storage.name, **values)

	def run_commit_callbacks(self):
		"""Do what a commit does after the data is written, without keeping the test data."""
		frappe.db.after_commit.run()

	def assert_in_bucket(self, key, bucket=None, content=b"hello"):
		self.assertEqual((bucket or self.bucket).read(key), content)

	def assert_not_in_bucket(self, key, bucket=None):
		with self.assertRaises(S3Error):
			(bucket or self.bucket).read(key)
