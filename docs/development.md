# Development, compatibility and releases

Read AGENTS.md, current README/release notes, relevant source/tests and active work before changes. This repository owns `mypyllant` implementation requirements. The owner's private Home Assistant hub coordinates shared interfaces and worker claims; public contributors do not need private household data. Home AI is outside that ecosystem project.

## Requirements and contracts

Preserve existing behavior, public APIs, HA registry identity, Recorder IDs/units/history and persistent stores. Distinguish physical measurements, configuration, derived diagnostics and estimates. Review consumers before changing source semantics. Keep administrator-only APIs, bounded cloud/Recorder load, graceful unavailable/restart behavior, versioned frontend assets and mobile navigation. Household mappings and runtime evidence belong in private configuration; public tests are synthetic.

## Worker protocol

Record task acceptance, exact base, unique branch, path/contract resources and next action on the task issue; central task tracking is the fallback when repository Issues are disabled. Owner ecosystem workers reserve overlapping paths and `@release` using current hub claims ledger SHA compare-and-swap. No automatic claim expiry. Use scoped PRs, inspect concurrent work, reconcile moved bases, require exact checks and expected-head merge, then verify main. Hand over actual evidence and blockers.

## Automated publication

After exact validation and merge to current `main`, create `release/vVERSION` at that exact current default SHA. The existing release workflow validates before qualification. Never put unmerged code on a release branch, reuse an old release branch or tag by hand.

Policy: `.github/release-policy.json`; guard: `.github/release_guard.py`; tests: `python -m unittest discover -s .github -p test_release_guard.py -v`. Canonical guard/test copies are versioned in the private coordination hub and read-only drift audit checks hashes; update intentional guard changes together. There is no runtime dependency on the hub or a private reusable action.

The guard verifies origin/event, successful current default-branch source, manifest/tag agreement, stable numeric ordering and immutable release inventory. Existing stable versions are skipped only when both `custom_components/mypyllant` and `hacs.json` match the existing tag exactly. A runtime/distribution change without a new version fails. A tag without a stable release is investigated, never retargeted. New versions require `RELEASE_NOTES.md` (replace the version placeholder where present). Preserve existing source/ZIP HACS layout. Publishers are serialized and never cancel an in-flight publication. Do not merge unrelated default-branch changes while qualification runs.

Documentation/tests/workflow-only improvements with identical installable content require no artificial integration upgrade. Any changed runtime or distribution metadata requires a new integration version and successful publication. Record exact candidate/main SHA, successful validation and publisher runs, actual release/tag and limitations; verify publication by readback. CI/release is not installation or live acceptance. Back up before a later owner-performed HACS upgrade, preserve config entries and history, restart when required, and record installed files/loaded version/functional checks independently. No automatic Recorder repair or physical-setting changes are authorized by governance work.

## Audit follow-up

2026-12-08 governance: coordination/release safeguards only, unless a separately noted metadata candidate is present. Existing source fixtures/lifecycle coverage and repository licence/topics/Issues status must be assessed honestly; do not mask new validation failures or invent upstream licences. Current exact validation workflows remain authoritative. Four forks have Issues disabled; use central issue #3 for administration follow-up. Missing live evidence remains explicitly unknown.


## Isolated development environment

The supported native interpreter is pinned in `.python-version` to **Python
3.14.2**. `uv.lock` pins the dependency/test environment (currently HA 2026.6.2).
The Docker smoke environment separately pins HA **2026.12.1**; its CI check
covers fresh boot and restart persistence, not every integration/cloud behavior.
See the [contribution guide](docs/3-contributing.md) for focused tests and
optional native client-library development.

### Docker

From the repository root, with Docker Compose v2 available:

```sh
docker compose up --detach
```

Open <http://127.0.0.1:18123> and create a fresh local HA user. There is no
bundled account, HACS instance, cloud config entry or imported Recorder database.
The checked-in configuration is minimal and has no discovery/physical controls.
Add the integration through this isolated HA's normal UI only when you explicitly
want to use a real Vaillant account; credentials remain in that local development
volume. Automated smoke tests use no Vaillant credentials or cloud entry.

The published port binds **127.0.0.1**, not the LAN. Code/configuration inputs
are read-only mounts. The project-scoped named `development-config` volume holds
only development configuration; do not substitute a production `/config` mount.
There is no fixed container name, host network, privileged mode, mandatory
`.env`, or sibling library checkout. To run independent copies, choose distinct
Compose project names and ports deliberately rather than sharing a config volume.

The initializer accepts an empty directory or its own
`.mypyllant-development.json` marker. It refuses existing unmarked state and
symlinked config/component targets. On a normal restart it refreshes only the
staged `mypyllant` code, retaining configuration, local accounts, Recorder data
and unrelated components. Missing or corrupt ownership is a review requirement,
never a reason to copy a marker into an existing installation or add a force flag.

```sh
docker compose down
```

This stops the development instance and retains its named volume. An intentional
reset of **this development project only** is:

```sh
docker compose down --volumes
```

That deletes its development state. Use the same reviewed Compose file/project
and verify the selected Docker context first. Never point this setup or its
cleanup commands at production configuration. The automated
`bash scripts/test-development-container` uses a unique project, boots the
pinned image, checks fresh onboarding and retained state after restart, then
removes only its own test project/volume.

### Native uv and VSCode

```sh
scripts/setup
scripts/develop
```

Setup uses `uv sync --locked --all-extras --dev` and `uv run prek install`.
The launcher uses the same guarded initializer in the ignored
`.dev/homeassistant` directory, then starts HA on loopback port 18123. It keeps
that development state on subsequent starts and leaves any older `config/`
directory alone. Do not run these commands against a live HA directory.

The VSCode dev container uses Python 3.14 and installs the pinned uv tool before
running the same setup script. Its forwarded port is 18123. Rebuild an existing
old Python 3.11 dev container before using the current project.

The former `docker/config.tar.gz` and environment example remain byte-preserved
under [docker/legacy](../docker/legacy/README.md), outside active startup mounts.
They document an inherited upstream fixture, not household deployment provenance
or a current rollback source. Development auth/database files must remain local
and untracked; contribute only synthetic minimized fixtures.


### Historical helper entry points

`scripts/precommit` now runs `uv run prek --all-files`. The old direct-tag
`scripts/release` and broad search/replace `scripts/update-mypyllant` shortcuts
are retired and fail with current-workflow instructions, making no mutations.
Their original bytes remain under `docker/legacy/scripts/` for provenance.

Use the Automated publication procedure above to release from a validated
current-main commit through a fresh `release/vVERSION` branch. For a deliberate
library dependency update, edit only `pyproject.toml`, regenerate `uv.lock` with
uv, update the integration manifest's matching requirement, then validate and
release normally. Do not recursively rewrite development configuration or use
an unverified local tag as an automatic dependency source.
