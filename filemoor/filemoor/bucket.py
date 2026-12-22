"""The only module that talks to an S3 server."""

import os
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import timedelta
from itertools import islice
from typing import BinaryIO
from urllib.parse import quote

import certifi
import urllib3
from minio import Minio
from minio.commonconfig import CopySource

CONNECT_TIMEOUT = 10
READ_TIMEOUT = 60
RETRY_STATUSES = (500, 502, 503, 504)


@dataclass(frozen=True)
class BucketObject:
	key: str
	size: int
	last_modified: str


class Bucket:
	def __init__(self, endpoint: str, name: str, region: str, secure: bool, access_key: str, secret_key: str):
		self.name = name
		self.client = Minio(
			endpoint=endpoint,
			region=region,
			secure=secure,
			access_key=access_key,
			secret_key=secret_key,
			http_client=get_http_client(),
		)

	def exists(self) -> bool:
		return self.client.bucket_exists(bucket_name=self.name)

	def put(self, key: str, stream: BinaryIO, size: int, content_type: str) -> None:
		self.client.put_object(
			bucket_name=self.name, object_name=key, data=stream, length=size, content_type=content_type
		)

	def put_file(self, key: str, path: str, content_type: str) -> None:
		self.client.fput_object(
			bucket_name=self.name, object_name=key, file_path=path, content_type=content_type
		)

	def open(self, key: str) -> "BucketStream":
		return BucketStream(self.client.get_object(bucket_name=self.name, object_name=key))

	def read(self, key: str) -> bytes:
		with self.open(key) as stream:
			return stream.read()

	def download(self, key: str, path: str) -> None:
		self.client.fget_object(bucket_name=self.name, object_name=key, file_path=path)

	def copy(self, key: str, new_key: str) -> None:
		self.client.copy_object(bucket_name=self.name, object_name=new_key, source=CopySource(self.name, key))

	def remove(self, key: str) -> None:
		self.client.remove_object(bucket_name=self.name, object_name=key)

	def presign(self, key: str, seconds: int, headers: dict[str, str]) -> str:
		return self.client.presigned_get_object(
			bucket_name=self.name,
			object_name=key,
			expires=timedelta(seconds=seconds),
			response_headers={f"response-{name}": value for name, value in headers.items()},
		)

	def presign_put(self, key: str, seconds: int) -> str:
		return self.client.presigned_put_object(
			bucket_name=self.name, object_name=key, expires=timedelta(seconds=seconds)
		)

	def stat(self, key: str) -> BucketObject:
		item = self.client.stat_object(bucket_name=self.name, object_name=key)
		return BucketObject(key, item.size or 0, str(item.last_modified or ""))

	def get_plain_url(self, key: str) -> str:
		"""The address of an object without a signature, as a stranger would try it."""
		return self.presign(key, 60, {}).split("?")[0]

	def list(self, prefix: str, start_after: str | None, limit: int) -> list[BucketObject]:
		objects = self.client.list_objects(
			bucket_name=self.name, prefix=prefix, recursive=True, start_after=start_after
		)
		return [
			BucketObject(item.object_name, item.size or 0, str(item.last_modified or ""))
			for item in islice(objects, limit)
		]


class BucketStream:
	"""An open download. Close it, or the connection stays busy."""

	def __init__(self, response):
		self.response = response
		self.size = int(response.headers["Content-Length"])
		self.content_type = response.headers.get("Content-Type") or "application/octet-stream"

	def __enter__(self) -> "BucketStream":
		return self

	def __exit__(self, *_error) -> None:
		self.close()

	def read(self, size: int | None = None) -> bytes:
		return self.response.read(size)

	def chunks(self, size: int) -> Iterator[bytes]:
		while chunk := self.response.read(size):
			yield chunk

	def close(self) -> None:
		self.response.close()
		self.response.release_conn()


def get_http_client() -> urllib3.PoolManager:
	"""Minio waits five minutes by default. That would block a web worker for as long."""
	return urllib3.PoolManager(
		timeout=urllib3.Timeout(connect=CONNECT_TIMEOUT, read=READ_TIMEOUT),
		cert_reqs="CERT_REQUIRED",
		ca_certs=os.environ.get("SSL_CERT_FILE") or certifi.where(),
		retries=urllib3.Retry(total=2, backoff_factor=0.2, status_forcelist=RETRY_STATUSES),
	)


def content_disposition(file_name: str, as_attachment: bool) -> str:
	kind = "attachment" if as_attachment else "inline"
	return f"{kind}; filename*=UTF-8''{quote(file_name, safe='')}"
