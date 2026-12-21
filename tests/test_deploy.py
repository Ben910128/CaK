"""Exercise the installed entry point from separate projects and fresh processes."""

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import install  # noqa: E402


class Deployment(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.home = self.base / "Test User"
        self.folder = self.base / "SAS 业务"
        self.folder.mkdir()
        self.installed = install.install(self.home)
        self.entry = self.installed["launcher"]

    def call(self, *args, cwd=None, fails=False):
        result = subprocess.run(
            [sys.executable, self.entry, *args],
            cwd=cwd or self.folder,
            capture_output=True,
            encoding="utf8",
            timeout=60,
        )
        self.assertEqual(result.returncode, 1 if fails else 0, result.stderr)
        return json.loads(result.stderr if fails else result.stdout)

    def test_install_conflicts_and_profiles(self):
        self.assertTrue(install.install(self.home, True)["verified"])
        toml = self.home / ".codex/agents/cak.toml"
        self.assertIn("developer_instructions", toml.read_text(encoding="utf8"))
        self.assertIn(
            "name: CaK", (self.home / ".copilot/agents/cak.agent.md").read_text(encoding="utf8")
        )
        self.assertIn(
            "name: cak", (self.home / ".agents/skills/cak/SKILL.md").read_text(encoding="utf8")
        )
        toml.write_bytes(b"local edits")
        with self.assertRaises(ValueError):
            install.install(self.home)
        self.assertEqual(toml.read_bytes(), b"local edits")
        self.assertFalse(list((self.home / ".cak/releases").rglob("*.db")))

    def test_sample_resume_after_upgrade(self):
        p = self.call("init", "--sample")
        self.assertEqual(p["depth"], 2)
        self.assertEqual(
            self.call("info", cwd=self.folder / "source/common")["project_id"], p["project_id"]
        )
        c = "deposit/campaign1"
        out = self.call("analyze", c, "--task", "same")
        self.assertEqual(out["status"], "awaiting_review")
        state = self.folder / ".cak-tasks/same/state.json"
        old = state.read_bytes()
        db = self.folder / "knowledge/code_knowledge.db"
        review = db.read_bytes()
        runtime = install.runtime()
        runtime["version.json"] = b'{"version":"2.0.1","project_format":1}'
        with patch.object(install, "runtime", return_value=runtime):
            newer = install.install(self.home)
        self.assertNotEqual(newer["engine"], self.installed["engine"])
        self.assertEqual(old, state.read_bytes())
        self.assertEqual(review, db.read_bytes())
        r = self.call("resume", "--task", "same", "--preview")
        self.assertEqual(r["last_run"]["reused"], ["project", "macro", "dag"])
        self.assertEqual(r["status"], "draft_ready")
        self.assertEqual(len(r["outputs"]), 2)
        self.assertIn("same", Path(r["delivery"]).read_text(encoding="utf8"))
        self.assertEqual(self.call("benchmark")["result"]["passed"], 5)
        self.assertTrue(self.call("ground-truth")["manual_review_required"])
        self.assertFalse(self.call("status")["stale"])
        self.assertFalse(self.call("resume")["released"])
        self.assertEqual(
            self.call("trace", "--table", "WRK.CLEAN", "--field", "METRIC_WAN")["sources"],
            ["ODS.TERM_CONTRACT@0.PRINCIPAL"],
        )

    def test_scoped_tasks_and_multiple_choices(self):
        for name in ("one", "two"):
            folder = self.folder / name
            self.call("init", "--project", str(folder), "--depth", "1")
            shutil.copytree(
                ROOT / "discovery_lab/source/campaigns/Term30", folder / "source/campaigns/Term30"
            )
            self.call("analyze", "Term30", "--task", "same", cwd=folder)
            self.assertEqual(self.call("status", cwd=folder)["workspace"], str(folder))
        self.call("analyze", "Term30", "--task", "more", cwd=self.folder / "one")
        self.assertIn("--task", self.call("resume", cwd=self.folder / "one", fails=True)["error"])
        self.assertEqual(len(self.call("list", cwd=self.folder / "two")), 1)
        self.call("status", "--task", "more", cwd=self.folder / "two", fails=True)
        self.call("list", fails=True)

    def test_existing_config_and_sources_are_preserved(self):
        config = self.folder / "config.json"
        config.write_bytes(b'{"campaign_depth":2,"project_id":"existing"}')
        self.call("init", "--sample", fails=True)
        self.assertEqual(self.call("init")["depth"], 2)
        self.assertEqual(config.read_bytes(), b'{"campaign_depth":2,"project_id":"existing"}')
        self.call("init", "--depth", "1", fails=True)
        self.assertEqual(self.call("init")["depth"], 2)


if __name__ == "__main__":
    unittest.main()
