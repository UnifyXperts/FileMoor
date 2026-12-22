"""What differs between S3 providers: addresses, and the policies to paste in the AWS console."""

import json
import re

import frappe
import requests
import urllib3
from frappe import _

AMAZON_S3 = "Amazon S3"
CLOUDFLARE_R2 = "Cloudflare R2"
POLICY_VERSION = "2012-10-17"


def clean_endpoint(endpoint: str | None) -> str:
	"""Consoles show the endpoint with https:// and the bucket name. Keep only the host and port."""
	return (endpoint or "").strip().split("://")[-1].split("/")[0]


def get_aws_endpoint(region: str) -> str:
	return f"s3.{region}.{get_aws_domain(region)}"


def get_aws_domain(region: str) -> str:
	return "amazonaws.com.cn" if region.startswith("cn-") else "amazonaws.com"


def is_aws_region(region: str | None) -> bool:
	return bool(re.fullmatch(r"[a-z]{2}(-[a-z]+)+-\d", region or ""))


def get_direct_url(storage) -> str:
	"""The address where the bucket itself serves a public file."""
	if storage.provider == AMAZON_S3 and "." not in storage.bucket_name:
		return f"https://{storage.bucket_name}.{get_aws_endpoint(storage.region)}"
	# A dot in the bucket name breaks the certificate of the other form
	protocol = "https" if storage.secure else "http"
	return f"{protocol}://{storage.endpoint}/{storage.bucket_name}"


def get_policies(storage) -> dict[str, str]:
	"""The JSON to paste in the AWS console. MinIO reads the same format."""
	bucket = f"arn:{get_partition(storage.region)}:s3:::{storage.bucket_name}"
	folder = f"{bucket}/{storage.key_prefix}" if storage.key_prefix else bucket
	policies = {
		"access": [
			allow("FindBucket", ["s3:ListBucket"], bucket),
			allow(
				"UseFiles",
				["s3:GetObject", "s3:PutObject", "s3:DeleteObject", "s3:AbortMultipartUpload"],
				f"{folder}/*",
			),
		],
		"public": [{**allow("ReadPublicFiles", ["s3:GetObject"], f"{folder}/public/*"), "Principal": "*"}],
		"cdn": [
			{
				**allow("CloudFrontReadsPublicFiles", ["s3:GetObject"], f"{folder}/public/*"),
				"Principal": {"Service": "cloudfront.amazonaws.com"},
				"Condition": {"StringEquals": {"AWS:SourceArn": "PASTE-YOUR-DISTRIBUTION-ARN"}},
			}
		],
	}
	return {
		name: json.dumps({"Version": POLICY_VERSION, "Statement": statements}, indent=2)
		for name, statements in policies.items()
	}


def get_cors_rule(origin: str) -> str:
	"""Lets the pages of this site upload to the bucket. Amazon S3 and Cloudflare R2 take the same JSON."""
	rule = {
		"AllowedOrigins": [origin],
		"AllowedMethods": ["PUT"],
		"AllowedHeaders": ["*"],
		"MaxAgeSeconds": 3000,
	}
	return json.dumps([rule], indent=2)


def allow(sid: str, actions: list[str], resource: str) -> dict:
	return {"Sid": sid, "Effect": "Allow", "Action": actions, "Resource": resource}


def get_partition(region: str) -> str:
	if region.startswith("cn-"):
		return "aws-cn"
	return "aws-us-gov" if region.startswith("us-gov-") else "aws"


def explain_error(error: Exception) -> str:
	"""Turn an S3 error into what is wrong and what to do."""
	if isinstance(error, (urllib3.exceptions.HTTPError, requests.RequestException)):
		return _("No answer. Check the address, the HTTPS setting and the firewall of this server.")
	code = getattr(error, "code", "")
	return {
		"InvalidAccessKeyId": _("The provider does not know this Access Key. Copy it again."),
		"SignatureDoesNotMatch": _(
			"The Secret Key does not match the Access Key. Copy it again, or make a new key."
		),
		"AccessDenied": _(
			"The key is valid but has no permission for this. Check the policy of its user and the bucket name in it."
		),
		"NoSuchBucket": _("There is no bucket with this name. Check the spelling."),
		"PermanentRedirect": _("The bucket is in another region. Copy the region from the bucket list."),
		"AuthorizationHeaderMalformed": _("The region is wrong. Copy the region from the bucket list."),
		"RequestTimeTooSkewed": _("The clock of this server is wrong. Correct it, then try again."),
	}.get(code) or _("The provider answered: {0}").format(frappe.utils.escape_html(str(error))[:300])
