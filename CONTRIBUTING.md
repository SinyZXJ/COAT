# Contributing to COAT

COAT gives a bounded contribution a workspace and a reviewed route back to its
source. New domains extend the same kernel.

> Avoid unnecessary secondary labels and descriptions. Let the layout do the explaining.

Use grouping and control placement to clarify the task and next action. Preserve
accessible labels, scope, conflicts and recovery. Follow [AGENTS.md](AGENTS.md).

## Development

Python 3.11+, Node for browser formatting/audio processor checks, and Docker plus
OpenSSL for the isolated collaboration environment:

```sh
python -m venv .venv
# Activate .venv using your platform's shell.
python -m pip install -e ".[dev]"
npm ci --ignore-scripts
python -m ruff format coat scripts scenarios tests
npm run format
python -m ruff check coat scripts scenarios tests
python -m pytest -q
npm run test:audio
npm run test:selection
python -m build
python scripts/installed_check.py
```

The README contains the full scenario command. On Linux, if your UID/GID is not
1000, export `COAT_UID=$(id -u)` and `COAT_GID=$(id -g)` before Docker Compose.
The owner container writes as your user; participant containers cannot mount its
files. Test credentials, certificates and sources stay under ignored `.coat/`.
CI uploads only the sanitized report and screenshots, never database or key files.

## Adapters

Implement `prepare`, `validate_result` and `plan` from `coat.contracts.Adapter`.
Optionally implement `compose(selections, operation_id, export_dir)` for compatible
multi-contribution changes. Register an instance with `Registry`, then pass that
registry to `Store`. Planning returns summaries, source checks and proposed bytes;
only the kernel publishes them.

Provide a representative round trip with an independent expected result. Verify
what changes and what stays intact, plus meaningful source-conflict or invalid
result cases. A dedicated editor is optional; unknown workspaces use a JSON
editor. No task-supplied code or markup is executed.

Document limits precisely. File-format checks do not establish native app
compatibility, synthetic audio does not establish recording quality, and a
successful automated workflow does not establish human usefulness.

[Design](docs/kernel-design.md) · [Protocol](CONTRACT.md) · [Evidence](docs/verification.md)
