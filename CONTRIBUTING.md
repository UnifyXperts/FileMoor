# Contributing to FileMoor

Thank you for your help. Everyone who takes part must follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Set Up

You need a bench with Frappe v16, and a site for tests.

```bash
bench get-app https://github.com/UnifyXperts/FileMoor --branch develop
bench --site <site> install-app filemoor
bench --site <site> set-config allow_tests true
pip install pre-commit
pre-commit install
```

## Make a Change

- Start a branch from `develop`.
- A new feature is an option, and it is off by default.
- Only `bucket.py` talks to an S3 server.
- A move makes the new copy first. The old copy goes after the commit. A failure at any point must leave one good copy.
- Never take the key of an object from a request. Anyone who can add a File could then read any object in the bucket.
- Add or change a test for each change. A bug fix gets a test that fails without the fix.
- Update the [wiki](https://github.com/UnifyXperts/FileMoor/wiki) when users see the change. Say in the pull request which pages changed.
- Make one commit for each logical change.

## Test

The tests need an S3 server with the access key `testing` and the secret key `testing123`. Moto is enough:

```bash
uvx --from "moto[server]" moto_server -p 9555
FILEMOOR_TEST_S3=127.0.0.1:9555 bench --site <site> run-tests --app filemoor
```

Without `FILEMOOR_TEST_S3`, the tests that need a bucket are skipped.

Stop the workers of the bench first. The tests run the background jobs themselves, and a worker would run them a second time.

Run the code checks before you push:

```bash
pre-commit run --all-files
```

## Send a Pull Request

1. Push your branch, and open a pull request to `develop`.
2. Start the title with a conventional commit type: `feat`, `fix`, `perf`, `refactor`, `docs`, `style`, `test`, `build`, `ci`, `chore` or `revert`. For example: `fix: keep the name of a moved file`.
3. Say what changes for the user, and how you tested it.

CI checks the title, runs the code checks and the Frappe semgrep rules, and runs all the tests.

## Releases

`develop` goes to `version-16` in a release pull request. A release reads the commit types:

- `fix:` gives a patch version.
- `feat:` gives a minor version.
- `feat!:`, or a `BREAKING CHANGE:` footer, gives a major version. Explain the change in the footer.
- The other types give no release.

After a release, the Marketplace workflow opens a pull request on `frappe/marketplace`. It lists the new version in Frappe's app registry, which Pilot reads.

## Security

Do not report a security problem in a public issue. See [SECURITY.md](SECURITY.md).
