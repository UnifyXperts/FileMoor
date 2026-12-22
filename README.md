<img src="./filemoor/public/images/logo.svg" alt="FileMoor logo" width="64" align="left"/>

# FileMoor

**Keep the files of Frappe and ERPNext in your own S3 bucket, with private files kept private.** A Frappe app for version 16 by UnifyXperts.

[![Release](https://img.shields.io/github/v/release/UnifyXperts/FileMoor)](https://github.com/UnifyXperts/FileMoor/releases)
[![License: GPL v3](https://img.shields.io/badge/License-GPL_v3-blue.svg)](license.txt)

[User guide](https://github.com/UnifyXperts/FileMoor/wiki) · [Install](#install) · [Releases](https://github.com/UnifyXperts/FileMoor/releases) · [Report a problem](https://github.com/UnifyXperts/FileMoor/issues/new/choose)

---

## Set up without guessing

The **FileMoor** page in the desk walks you through one storage at a time:

1. Choose Amazon S3, Cloudflare R2, MinIO, or another service that works like S3.
2. Follow the exact steps in the console of your provider. The access policy is ready to copy, and allows only what the app needs.
3. Run the check. It uploads, reads and deletes a small test file, and tries to open a private file as a stranger would.
4. Choose what goes to the bucket: all new files, some folders, or only the files that you pick.

A storage turns on only after every check passes.

## What stays the same

- Users attach, open and delete files as before, with the access rules of Frappe.
- Links in emails and web pages keep working after a file moves.
- You can go back. Move files to **This server**, and they are on the disk of the site again.

## Options

Each option is off until you turn it on.

| Option | What it does |
| --- | --- |
| Temporary bucket links | The browser gets large files, such as videos, from the bucket and not through your server |
| Public Base URL | Public files link straight to the bucket or a CDN |
| Large uploads | The browser sends files of up to 5 GB straight to the bucket |
| Daily check | Tells the System Managers when a key stops working or a private file becomes public |
| Site backups | A daily or weekly backup of the site in the bucket |
| Archive | Moves old files to another storage, for example one that costs less |
| Ignored DocTypes | Files of these DocTypes stay on the server |

The app also has a **Bucket Files** page, which finds files that nothing uses, and a **Usage** report by DocType.

## Requirements

- Frappe v16 and Python 3.14. ERPNext is optional.
- A bucket, and an access key that can list, read, write and delete its objects.

## Install

```bash
bench get-app https://github.com/UnifyXperts/FileMoor --branch version-16
bench --site <site> install-app filemoor
```

Then open **FileMoor** in the desk. Only a System Manager can see it.

Before you uninstall the app, move all files back to **This server**. The uninstall stops while a storage holds files.

## Background jobs

| Job | When |
| --- | --- |
| Continue a move that was interrupted | Every hour |
| Check the storages, archive old files, back up the site | Every day, for the options that are on |

The scheduler and the workers of the site must run.

## Common problems

| Problem | What to do |
| --- | --- |
| The check says that anyone can open private files | Allow public access to the `public` folder only. Cloudflare R2 makes a whole bucket public, so keep public access off there. |
| "The provider does not know this Access Key" | Copy the key again. A new key can need a minute to work. |
| A new file is on the server and not in the bucket | The bucket did not answer, so the app kept the file safe on the server. Read the Error Log, then move the file. |
| Large uploads fail in the browser | Add the CORS rule that the setup shows to the bucket. |
| "Storage Disabled" | Turn the storage on. Files of a disabled storage open, but nobody can add, move or delete them. |

A site backup holds the database and the site config with its encryption key. Keep the bucket private.

## User guide

The [wiki](https://github.com/UnifyXperts/FileMoor/wiki) has the full guide.

## Develop

[CONTRIBUTING.md](CONTRIBUTING.md) explains how to set up a test site, run the tests and send a pull request. To report a security problem, see [SECURITY.md](SECURITY.md).

## License

GPL-3.0. See [license.txt](license.txt).

Amazon S3, Cloudflare R2 and MinIO are trademarks of their owners. FileMoor is not affiliated with or endorsed by them.
