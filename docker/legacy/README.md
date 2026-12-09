# Inactive upstream development fixture

`config.tar.gz` and `.env.sample` were moved here byte for byte from the old
`docker/` directory. Active Compose/entrypoint code neither mounts nor extracts
them. They are historical provenance, not a way to initialize or restore HA.

The archive is the inherited signalkraft development fixture, with documented
synthetic `test`/`test` login state and Recorder files. Its Git blob is
`9b1ba54538c03471b60d39300ab6b1d83d3cbda4`, retained from this fork at
`c3d186f644541603bbd9b07d52d45da018dcb440`. Identical upstream origin was verified
during the ecosystem audit; this is not evidence that household credentials
were uploaded. Do not infer that arbitrary generated archives are sanitized.

Use [the current development guide](../../docs/development.md#isolated-development-environment)
for fresh onboarding and owned persistent state. Never unpack this archive into
production or enable it as an automatic startup source. All old commits/tags
remain intact; no history rewrite or runtime integration change is involved.


`scripts/release` and `scripts/update-mypyllant` (under this directory's `scripts/`)
retain the original helper text. They are non-executable references only; do not
use their manual tagging or recursive replacement behavior. Active `scripts/`
entry points explain the current safe workflow and do not call these copies.
