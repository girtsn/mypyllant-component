"""Development setup must never adopt or overwrite an unrelated HA config."""

import importlib.util
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    "development_initializer", ROOT / "docker/initialize.py"
)
assert SPEC is not None and SPEC.loader is not None
initializer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(initializer)


class DevelopmentSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.source = self.root / "component"
        self.source.mkdir()
        (self.source / "manifest.json").write_text(
            json.dumps({"domain": "mypyllant", "version": "0.0.0"})
        )
        (self.source / "__init__.py").write_text("# Synthetic component version one\n")
        self.template = self.root / "template.yaml"
        self.template.write_text("homeassistant:\n  name: Synthetic development\n")
        self.config = self.root / "isolated"

    def initialize(self):
        return initializer.initialize(self.config, self.source, self.template)

    def snapshot(self):
        return {
            str(p.relative_to(self.config)): p.read_bytes()
            for p in self.config.rglob("*")
            if p.is_file()
        }

    def test_new_config_is_private_and_contains_no_imported_auth_or_history(self):
        result = self.initialize()
        self.assertEqual(result["status"], "initialized")
        self.assertFalse(result["imported_auth_or_history"])
        self.assertEqual(
            (self.config / "configuration.yaml").read_bytes(),
            self.template.read_bytes(),
        )
        self.assertEqual(
            (self.config / initializer.MARKER).stat().st_mode & 0o777, 0o600
        )
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o700)
        self.assertFalse((self.config / ".storage").exists())
        self.assertFalse(list(self.config.glob("*.db*")))

    def test_restart_preserves_config_auth_history_and_other_components(self):
        self.initialize()
        storage = self.config / ".storage"
        storage.mkdir()
        (storage / "auth").write_text("SYNTHETIC_KEEP_AUTH")
        (self.config / "home-assistant_v2.db").write_bytes(b"SYNTHETIC_KEEP_RECORDER")
        (self.config / "configuration.yaml").write_text("# Keep developer changes\n")
        other = self.config / "custom_components/unrelated"
        other.mkdir()
        (other / "__init__.py").write_text("# Keep unrelated component\n")
        target = self.config / "custom_components/mypyllant"
        (target / "obsolete.py").write_text("# Stale development source\n")
        before = self.snapshot()
        (self.source / "__init__.py").write_text("# Synthetic component version two\n")
        result = self.initialize()
        self.assertEqual(result["status"], "refreshed_owned_development")
        for path, data in before.items():
            if not path.startswith("custom_components/mypyllant/"):
                self.assertEqual((self.config / path).read_bytes(), data, path)
        self.assertFalse((target / "obsolete.py").exists())
        self.assertEqual(
            (target / "__init__.py").read_bytes(),
            (self.source / "__init__.py").read_bytes(),
        )
        self.assertFalse(list(target.parent.glob(".mypyllant-*")))

    def test_existing_unmarked_configuration_is_untouched(self):
        self.config.mkdir()
        (self.config / "configuration.yaml").write_text("# Existing installation\n")
        (self.config / "home-assistant_v2.db").write_bytes(
            b"SYNTHETIC_EXISTING_HISTORY"
        )
        before = self.snapshot()
        with self.assertRaisesRegex(initializer.InitializationError, "unmarked"):
            self.initialize()
        self.assertEqual(self.snapshot(), before)

    def test_invalid_marker_cannot_adopt_existing_configuration(self):
        self.config.mkdir()
        marker = self.config / initializer.MARKER
        for value in (
            "invalid JSON",
            "[]",
            '{"schema_version":1}',
            '{"schema_version":true,"purpose":"mypyllant-isolated-development"}',
        ):
            marker.write_text(value)
            before = self.snapshot()
            with (
                self.subTest(value=value),
                self.assertRaises((ValueError, initializer.InitializationError)),
            ):
                self.initialize()
            self.assertEqual(self.snapshot(), before)

    def test_configuration_directory_symlink_is_refused(self):
        external = self.root / "external"
        external.mkdir()
        self.config.symlink_to(external, target_is_directory=True)
        with self.assertRaises(initializer.InitializationError):
            self.initialize()
        self.assertEqual(list(external.iterdir()), [])

    def test_source_symlink_is_refused_before_configuration_creation(self):
        (self.source / "linked.txt").symlink_to(self.template)
        with self.assertRaises(initializer.InitializationError):
            self.initialize()
        self.assertFalse(self.config.exists())

    def test_unrelated_source_domain_is_refused_before_configuration_creation(self):
        (self.source / "manifest.json").write_text('{"domain":"unrelated"}')
        with self.assertRaises(initializer.InitializationError):
            self.initialize()
        self.assertFalse(self.config.exists())

    def test_missing_template_is_refused_before_configuration_creation(self):
        self.template.unlink()
        with self.assertRaises(initializer.InitializationError):
            self.initialize()
        self.assertFalse(self.config.exists())

    def test_custom_component_path_symlink_is_refused(self):
        self.initialize()
        custom = self.config / "custom_components"
        shutil.rmtree(custom)
        external = self.root / "external"
        external.mkdir()
        custom.symlink_to(external, target_is_directory=True)
        with self.assertRaises(initializer.InitializationError):
            self.initialize()
        self.assertEqual(list(external.iterdir()), [])

    def test_configuration_file_symlink_is_refused(self):
        self.initialize()
        target = self.config / "configuration.yaml"
        target.unlink()
        target.symlink_to(self.template)
        before = self.template.read_bytes()
        with self.assertRaises(initializer.InitializationError):
            self.initialize()
        self.assertEqual(self.template.read_bytes(), before)

    def test_copy_failure_preserves_previous_component_and_state(self):
        self.initialize()
        before = self.snapshot()
        with patch.object(
            initializer.shutil, "copytree", side_effect=OSError("Synthetic failure")
        ):
            with self.assertRaises(OSError):
                self.initialize()
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(list((self.config / "custom_components").glob(".mypyllant-*")))

    def test_swap_failure_restores_previous_component(self):
        self.initialize()
        before = self.snapshot()
        original = Path.rename

        def fail_stage(path, target):
            if path.name.startswith(".mypyllant-stage-"):
                raise OSError("Synthetic swap failure")
            return original(path, target)

        with patch.object(Path, "rename", fail_stage):
            with self.assertRaises(OSError):
                self.initialize()
        self.assertEqual(self.snapshot(), before)
        self.assertFalse(list((self.config / "custom_components").glob(".mypyllant-*")))

    def test_compose_is_local_persistent_and_has_no_legacy_fixture_mount(self):
        compose = yaml.safe_load((ROOT / "docker-compose.yml").read_text())
        service = compose["services"]["homeassistant"]
        self.assertTrue(all(port.startswith("127.0.0.1:") for port in service["ports"]))
        self.assertRegex(
            service["image"],
            r"^ghcr.io/home-assistant/home-assistant:[0-9]{4}\.[0-9]+\.[0-9]+$",
        )
        self.assertNotIn("container_name", service)
        self.assertNotIn("env_file", service)
        self.assertNotIn("network_mode", service)
        self.assertFalse(service.get("privileged", False))
        self.assertIn("development-config:/config", service["volumes"])
        self.assertFalse(compose["volumes"]["development-config"])
        for volume in service["volumes"]:
            if not volume.endswith(":/config"):
                self.assertTrue(volume.endswith(":ro"), volume)
        self.assertNotIn("config.tar.gz", json.dumps(compose))
        self.assertNotIn("../myPyllant", json.dumps(compose))
