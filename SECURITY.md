# Security Policy

## Supported Versions

We fix security problems in the latest release of the `version-16` branch, and in `develop`.

## Report a Problem

Do not open a public issue, a discussion or a pull request for a security problem.

1. Open the **Security** tab of this repository, and click **Report a vulnerability**.
2. If you cannot use the form, send an email to support@unifyxperts.com.

Tell us:

- The version or the commit that you tested.
- The steps that show the problem.
- What an attacker can do with it.

We reply to your report, and we tell you when the fix is released. Do not publish the problem until the fix is released.

## Areas to Check

These parts of the app protect files or secrets:

- `serving.py`. It answers `/file/...` for everyone, also without a login, and checks the access rules of Frappe before it sends a private file or a temporary link.
- The key of an object. It never comes from a request.
- Large uploads. `direct_upload.py` gives a desk user a link that writes one object. The link works for six hours.
- The secret key. It is in a Password field, and never goes to the browser.
- Site backups in the bucket. They hold the database and the encryption key of the site. Only a System Manager gets a link to one.
- Public files. The bucket may give out the `public` folder, and nothing else. The check of a storage tests this.
