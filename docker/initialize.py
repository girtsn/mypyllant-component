"""Initialize an owned development config without importing auth or history."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import shutil
import tempfile
from uuid import uuid4

MARKER = ".mypyllant-development.json"
OWNERSHIP = {"schema_version": 1, "purpose": "mypyllant-isolated-development"}


class InitializationError(Exception):
    """The selected directory is unsafe or cannot be initialized."""


def initialize(config_dir: Path, component_dir: Path, template: Path) -> dict:
    """Refresh only this component inside an empty or explicitly owned config."""
    component_dir = component_dir.absolute()
    config_dir = config_dir.absolute()
    if not component_dir.is_dir() or component_dir.is_symlink():
        raise InitializationError(
            "Development component source must be a regular directory"
        )
    if any(path.is_symlink() for path in component_dir.rglob("*")):
        raise InitializationError(
            "Development component source must not contain symlinks"
        )
    manifest = json.loads((component_dir / "manifest.json").read_text())
    if not isinstance(manifest, dict) or manifest.get("domain") != "mypyllant":
        raise InitializationError("Unexpected development integration domain")
    if template.is_symlink() or not template.is_file():
        raise InitializationError(
            "Development configuration template is missing or unsafe"
        )
    configuration = template.read_bytes()
    if config_dir.is_symlink() or (config_dir.exists() and not config_dir.is_dir()):
        raise InitializationError(
            "Development configuration must be a regular directory"
        )

    marker = config_dir / MARKER
    fresh = not config_dir.exists() or not any(config_dir.iterdir())
    if not fresh:
        if marker.is_symlink() or not marker.is_file():
            raise InitializationError(
                "Refusing an existing unmarked configuration; use a new development volume"
            )
        saved = json.loads(marker.read_text())
        if saved != OWNERSHIP or type(saved.get("schema_version")) is not int:
            raise InitializationError(
                "Refusing a configuration with an invalid development marker"
            )
    custom = config_dir / "custom_components"
    target = custom / "mypyllant"
    config_file = config_dir / "configuration.yaml"
    if (
        custom.is_symlink()
        or (custom.exists() and not custom.is_dir())
        or target.is_symlink()
        or (target.exists() and not target.is_dir())
        or config_file.is_symlink()
        or (config_file.exists() and not config_file.is_file())
    ):
        raise InitializationError("Refusing unsafe development configuration paths")

    config_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    if fresh:
        config_dir.chmod(0o700)
        descriptor = os.open(marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "w") as stream:
            json.dump(OWNERSHIP, stream)
            stream.write("\n")
    if not config_file.exists():
        descriptor = os.open(config_file, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(configuration)

    custom.mkdir(exist_ok=True)
    staged = Path(tempfile.mkdtemp(prefix=".mypyllant-stage-", dir=custom))
    backup = None
    try:
        shutil.copytree(
            component_dir,
            staged,
            dirs_exist_ok=True,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".git"),
        )
        if target.exists():
            backup = custom / (".mypyllant-previous-" + uuid4().hex)
            target.rename(backup)
        try:
            staged.rename(target)
        except OSError:
            if backup is not None:
                backup.rename(target)
                backup = None
            raise
    finally:
        if staged.exists():
            shutil.rmtree(staged)
        if backup is not None and backup.exists():
            shutil.rmtree(backup)
    return {
        "status": "initialized" if fresh else "refreshed_owned_development",
        "existing_configuration_preserved": not fresh,
        "imported_auth_or_history": False,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config-dir", type=Path, required=True)
    parser.add_argument("--component-dir", type=Path, required=True)
    parser.add_argument(
        "--template", type=Path, default=Path(__file__).with_name("configuration.yaml")
    )
    args = parser.parse_args()
    try:
        result = initialize(args.config_dir, args.component_dir, args.template)
    except (OSError, ValueError, TypeError, InitializationError) as err:
        raise SystemExit("Development initialization refused: " + str(err)) from None
    print(json.dumps(result))


if __name__ == "__main__":
    main()
