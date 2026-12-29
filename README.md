# ComposeDrift 1.0.0

Docker Compose 升级变更对照与回滚检查台 · Docker Compose upgrade and rollback review for TOS 7

## Build and verify

From the project root, use Python 3.10 with its standard library.

```sh
python -B -S packaging/build.py
python -B -S tests/test_composedrift.py -v
python -B -S packaging/test_packaging.py -v
```

The build refreshes the policy, both static pages and the two packages with SHA-256 sidecars in `dist/`. The packaging tests inspect these files directly. An optional developer check, `node tests/browser.cjs`, uses an existing Playwright installation and Edge with simulated proxy routing. Set PYTHON to the Python executable if needed. No browser test tools ship in the packages.

## Install and review

Choose x86_64 for amd64 or aarch64 for arm64 in TOS. The package expects TOS to provide /usr/bin/python3, a dedicated non-root app account, systemd and the authenticated proxy. The install hook verifies and installs both units. The service accepts only the systemd listener at /var/api/<app_id>.sock. The UI posts baseline and target objects to /v2/proxy/<app_id>/api/{json,html,csv}. TOS is responsible for authenticating sessions.

Use sanitized output from `docker compose config --format json`. Remove credentials and sensitive paths before loading. Environment names must use letters, digits and underscores, starting with a letter or underscore. The browser discards environment values before sending. The service independently drops them. Other reviewed fields can appear verbatim in downloads. Healthcheck test commands are compared but masked.

Compare snapshots generated with the same Compose options and syntax. The report covers selected service fields only. Top-level resource definitions, external files, image contents and database compatibility are outside its scope. It cannot restore a deployment. Follow the exported checklist with your own backups.

## Release checklist

Publish `site/composedrift/` under the portfolio site. On each target NAS install the corresponding package, open both samples from TOS, verify exports and test service restart, removal and reinstallation. Check proxy group permissions if the TOS proxy cannot connect. Local archive and simulated proxy checks do not establish hardware compatibility or marketplace acceptance.
