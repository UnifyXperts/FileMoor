// What the user does on the side of the provider. Every text names the console as it is labeled there.
// A guide is a list of steps: { text, link: [label, url], code, note }.

export const PROVIDERS = [
	{ value: "Amazon S3", icon: "cloud", text: __("A bucket in your AWS account.") },
	{ value: "Cloudflare R2", icon: "globe", text: __("No charge for downloads.") },
	{ value: "MinIO", icon: "server", text: __("A storage server that you run yourself.") },
	{ value: "Other", icon: "database", text: __("Any storage that works like S3.") },
];

export const PLACE = {
	"Amazon S3": __("In AWS"),
	"Cloudflare R2": __("In Cloudflare"),
	MinIO: __("On your MinIO server"),
	Other: __("At your provider"),
};

export const AWS_REGIONS = [
	["us-east-1", "US East (N. Virginia)"],
	["us-east-2", "US East (Ohio)"],
	["us-west-1", "US West (N. California)"],
	["us-west-2", "US West (Oregon)"],
	["ca-central-1", "Canada (Central)"],
	["sa-east-1", "South America (São Paulo)"],
	["eu-central-1", "Europe (Frankfurt)"],
	["eu-west-1", "Europe (Ireland)"],
	["eu-west-2", "Europe (London)"],
	["eu-west-3", "Europe (Paris)"],
	["eu-north-1", "Europe (Stockholm)"],
	["eu-south-1", "Europe (Milan)"],
	["ap-south-1", "Asia Pacific (Mumbai)"],
	["ap-south-2", "Asia Pacific (Hyderabad)"],
	["ap-southeast-1", "Asia Pacific (Singapore)"],
	["ap-southeast-2", "Asia Pacific (Sydney)"],
	["ap-northeast-1", "Asia Pacific (Tokyo)"],
	["ap-northeast-2", "Asia Pacific (Seoul)"],
	["me-central-1", "Middle East (UAE)"],
	["me-south-1", "Middle East (Bahrain)"],
	["af-south-1", "Africa (Cape Town)"],
].map(([value, label]) => ({ value, label: `${value} · ${label}` }));

const AWS_S3 = "https://console.aws.amazon.com/s3";
const AWS_IAM = "https://console.aws.amazon.com/iam/home#";
const R2 = "https://dash.cloudflare.com/?to=/:account/r2";

export function get_bucket_guide({ provider, region, bucket_name }) {
	const guides = {
		"Amazon S3": [
			{
				text: __("Open the form for a new bucket."),
				link: [
					__("Create bucket"),
					`${AWS_S3}/bucket/create?region=${encodeURIComponent(region || "us-east-1")}`,
				],
			},
			{ text: __("Check the region at the top right. Use one close to your ERP server.") },
			{
				text: __("Keep the type General purpose, and enter a bucket name."),
				note: __(
					"Use lowercase letters, numbers and hyphens, without dots. No one else in AWS can have the same name."
				),
			},
			{
				text: __("Keep ACLs disabled, and keep Block all public access on."),
				note: __(
					"Your files stay private. If you want direct public links, a later step shows the one change."
				),
			},
			{
				text: __("Turn on Bucket Versioning. This is optional."),
				note: __(
					"AWS then keeps deleted files, so you can get them back. Old versions use paid space."
				),
			},
			{
				text: __(
					"Leave the rest as it is, and click Create bucket. Then enter its name and region here."
				),
			},
		],
		"Cloudflare R2": [
			{ text: __("Create a bucket in R2."), link: [__("Create bucket"), `${R2}/new`] },
			{
				text: __("Do not turn on public access or a custom domain for it."),
				note: __("R2 makes the whole bucket public, with the private files in it."),
			},
			{
				text: __(
					"Open the Settings of the bucket and copy the S3 API address to Endpoint."
				),
			},
		],
		MinIO: [
			{
				text: __("Create a bucket. Replace myminio with the name of your server in mc."),
				code: `mc mb myminio/${bucket_name || "my-bucket"}`,
			},
			{ text: __("Make sure that this ERP server can reach the MinIO address.") },
		],
		Other: [
			{ text: __("Create a private bucket.") },
			{
				text: __(
					"Find the S3 endpoint and the region in the documentation of your provider."
				),
			},
		],
	};
	return guides[provider];
}

export function get_access_guide({ provider, bucket_name }, { access }) {
	const policy = `filemoor-${bucket_name}`;
	const guides = {
		"Amazon S3": [
			{
				text: __(
					"Create a policy. Select JSON, replace the text with this policy, and click Next."
				),
				link: [__("Create policy"), `${AWS_IAM}/policies/create`],
				code: access,
				note: __("It allows only what FileMoor needs, and only in this bucket."),
			},
			{ text: __("Give the policy this name, and click Create policy."), code: policy },
			{
				text: __("Create a user, such as filemoor. Do not give it access to the console."),
				link: [__("Create user"), `${AWS_IAM}/users/create`],
			},
			{
				text: __("Select Attach policies directly, select {0}, and create the user.", [
					policy,
				]),
			},
			{
				text: __(
					"Open the user. On Security credentials, click Create access key and select Application running outside AWS."
				),
				link: [__("Users"), `${AWS_IAM}/users`],
			},
			{
				text: __("Copy both keys here before you close that page."),
				note: __(
					"AWS shows the secret key only once. If you lose it, make a new access key."
				),
			},
		],
		"Cloudflare R2": [
			{
				text: __("Create an API token for R2."),
				link: [__("API tokens"), `${R2}/api-tokens`],
			},
			{
				text: __(
					"Select Object Read & Write, then Apply to specific buckets only, and select {0}.",
					[bucket_name]
				),
			},
			{
				text: __("Copy the Access Key ID and the Secret Access Key here."),
				note: __("Cloudflare shows the secret only once."),
			},
		],
		MinIO: [
			{ text: __("Save this policy as filemoor.json."), code: access },
			{
				text: __("Make a user with this policy. Choose your own secret key."),
				code: [
					"mc admin user add myminio filemoor YOUR-SECRET-KEY",
					"mc admin policy create myminio filemoor filemoor.json",
					"mc admin policy attach myminio filemoor --user filemoor",
				].join("\n"),
			},
			{
				text: __(
					"The access key is filemoor, and the secret key is the one that you chose."
				),
			},
		],
		Other: [
			{
				text: __(
					"Make an access key that can list the bucket, and read, write and delete its files."
				),
				note: __("If your provider takes AWS policies, use this one."),
				code: access,
			},
		],
	};
	return guides[provider];
}

export function get_public_guide({ provider, bucket_name, key_prefix }, policies) {
	const permissions = `${AWS_S3}/buckets/${encodeURIComponent(bucket_name)}?tab=permissions`;
	const folder = [bucket_name, key_prefix, "public"].filter(Boolean).join("/");
	const guides = {
		"Amazon S3": [
			{
				text: __(
					"On the Permissions tab of the bucket, edit Block public access. Clear the two boxes about bucket policies, and keep the two about ACLs."
				),
				link: [__("Bucket permissions"), permissions],
				note: __(
					"If AWS still refuses the next step, the same setting is on for your whole AWS account."
				),
			},
			{
				text: __("On the same tab, edit Bucket policy and paste this."),
				code: policies.public,
				note: __(
					"It opens the public folder only. If there is a policy, add this statement to it."
				),
			},
		],
		MinIO: [
			{
				text: __("Open the public folder only."),
				code: `mc anonymous set download myminio/${folder}`,
			},
		],
		Other: [
			{
				text: __("Let everyone read this folder of the bucket, and no other."),
				code: folder,
			},
		],
	};
	return guides[provider];
}

export function get_cors_guide({ provider, bucket_name }, cors) {
	const guides = {
		"Amazon S3": [
			{
				text: __(
					"On the Permissions tab of the bucket, edit Cross-origin resource sharing (CORS) and paste this."
				),
				link: [
					__("Bucket permissions"),
					`${AWS_S3}/buckets/${encodeURIComponent(bucket_name)}?tab=permissions`,
				],
				code: cors,
				note: __(
					"It lets the pages of this site send files to the bucket. Each upload still needs a signed link."
				),
			},
		],
		"Cloudflare R2": [
			{
				text: __("In the Settings of the bucket, add this CORS policy."),
				link: ["R2", R2],
				code: cors,
			},
		],
		MinIO: [
			{
				text: __(
					"Nothing to do, unless you limited MINIO_API_CORS_ALLOW_ORIGIN. Then add this site to it."
				),
			},
		],
		Other: [{ text: __("Add a CORS rule like this one to the bucket."), code: cors }],
	};
	return guides[provider];
}

export function get_cdn_guide({ provider, bucket_name }, policies) {
	if (provider !== "Amazon S3") {
		return [{ text: __("Point your CDN at the public folder of the bucket only.") }];
	}
	return [
		{
			text: __(
				"Create a CloudFront distribution with this bucket as its origin, and let CloudFront read the private bucket."
			),
			link: [
				__("CloudFront"),
				"https://console.aws.amazon.com/cloudfront/v4/home#/distributions",
			],
		},
		{
			text: __(
				"CloudFront adds a bucket policy that opens the whole bucket. Replace it with this one, and enter the ARN of the distribution."
			),
			link: [
				__("Bucket permissions"),
				`${AWS_S3}/buckets/${encodeURIComponent(bucket_name)}?tab=permissions`,
			],
			code: policies.cdn,
			note: __("Without this change, anyone with a link can open private files."),
		},
		{ text: __("Copy the domain name of the distribution here.") },
	];
}
