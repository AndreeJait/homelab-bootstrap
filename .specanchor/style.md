# Code style: home-server-os

How code in this repository should look, and which commands check it.
Agents: read this before writing code. General rules come from the `specanchor` skill.

<!-- specanchor:detected:start -->
## Detected (by `specanchor scan`, do not edit)

- Languages: Shell (3 files), Python (2 files)

### Check commands

- No lint/test scripts found. Ask the human which commands to run.
<!-- specanchor:detected:end -->

## House style

- Shell: `set -euo pipefail`, functions, `die`/`fail` helpers for errors; must pass shellcheck.
- Python (`bin/setup-wizard`): stdlib + PyYAML only (both ship with Ubuntu Server); pure functions get unit tests.
- Ansible: `ansible.builtin` modules first, FQCNs, role-prefixed variables; must pass ansible-lint `production`.

### Check commands

- `shellcheck bin/homeserver scripts/build-iso.sh system/homeserver-profile.sh .githooks/pre-commit`
- `python3 -B -m unittest discover -s tests`
- `cd ansible && ansible-playbook --syntax-check -i localhost, site.yml && ansible-lint --offline site.yml roles`

<!-- Short rules that lint can't check. One line each. Examples:
- Services return `Result<T>`, never throw.
- Use `logger` from `@libs/backend`, never `console`.
- One React component per file.
-->

## Code to imitate

<!-- 2–3 files you consider good examples. Agents copy what they see.
- `apps/apis/src/modules/orders/orders.service.ts`: service layout, error handling
-->
