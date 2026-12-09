"""Obsolete helpers must not mutate references or ignored development state."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class LegacyHelperTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.project = self.root / "project"
        scripts = self.project / "scripts"
        scripts.mkdir(parents=True)
        for name in ("release", "update-mypyllant", "precommit"):
            shutil.copyfile(ROOT / "scripts" / name, scripts / name)
        state = self.project / ".dev/homeassistant"
        state.mkdir(parents=True)
        (state / "home-assistant_v2.db").write_bytes(
            b"SYNTHETIC_KEEP_HISTORY myPyllant==0.0.0"
        )
        self.trace = self.root / "commands.jsonl"
        tools = self.root / "tools"
        tools.mkdir()
        for name in ("git", "gh", "uv", "grep", "sed", "xargs", "pre-commit"):
            tool = tools / name
            tool.write_text(
                "#!" + sys.executable + "\n"
                "import json,os,sys\n"
                "with open(os.environ['HELPER_TRACE'],'a') as stream:\n"
                "    stream.write(json.dumps([os.path.basename(sys.argv[0]),*sys.argv[1:]])+'\\n')\n"
            )
            tool.chmod(0o755)
        self.environment = {
            **os.environ,
            "PATH": str(tools) + os.pathsep + os.environ["PATH"],
            "HELPER_TRACE": str(self.trace),
        }

    def test_retired_helpers_cannot_tag_or_rewrite_private_development_state(self):
        history = self.project / ".dev/homeassistant/home-assistant_v2.db"
        before = history.read_bytes()
        for name in ("release", "update-mypyllant"):
            with self.subTest(helper=name):
                result = subprocess.run(
                    ["/bin/bash", str(self.project / "scripts" / name)],
                    cwd=self.project,
                    env=self.environment,
                    text=True,
                    capture_output=True,
                    check=False,
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("retired", result.stderr)
                self.assertFalse(self.trace.exists())
                self.assertEqual(history.read_bytes(), before)

    def test_precommit_uses_uv_and_preserves_caller_arguments(self):
        result = subprocess.run(
            [
                "/bin/bash",
                str(self.project / "scripts/precommit"),
                "--show-diff-on-failure",
            ],
            cwd=self.project,
            env=self.environment,
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = [json.loads(line) for line in self.trace.read_text().splitlines()]
        self.assertEqual(
            calls, [["uv", "run", "prek", "--all-files", "--show-diff-on-failure"]]
        )

    def test_original_mutation_helpers_are_preserved_as_inactive_references(self):
        expected = {
            "release": "fe430519262c3145c3aee15a862d2244272a6375",
            "update-mypyllant": "d6802f6e028a922a9f58adbb0967854c95e7d0ee",
        }
        for name, blob in expected.items():
            path = ROOT / "docker/legacy/scripts" / name
            data = path.read_bytes()
            self.assertEqual(
                hashlib.sha1(
                    b"blob " + str(len(data)).encode() + b"\0" + data
                ).hexdigest(),
                blob,
            )
            self.assertEqual(path.stat().st_mode & 0o111, 0)
