"""Offline restart tests. Fixtures never call review APIs or write approval records."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME))
import harness as h  # noqa: E402
from cak.baseline import package  # noqa: E402
from cak.project import Project, digest  # noqa: E402


class Harness(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        for k in ("source", "metadata"):
            shutil.copytree(HOME / "discovery_lab" / k, self.work / k)
        store = patch.object(h, "STORE", self.work / "tasks")
        store.start()
        self.addCleanup(store.stop)
        h.STORE.mkdir()
        self.c = "Term30"
        self.a = h.Agent(self.work)
        self.addCleanup(self.a.close)
        self.root, self.state = h.create(self.a, self.c, "example")

    def restart(self, **kw):
        a = h.Agent(self.work)
        try:
            return h.resume(a, *h.choose(self.root.name), **kw)
        finally:
            a.close()

    def test_renamed_workspace_keeps_original_state(self):
        old_home = self.work / "CoK"
        new_home = self.work / "CaK"
        (new_home / "advanced/source/campaigns").mkdir(parents=True)
        state = dict(self.state, workspace=str(old_home / "advanced"))
        with patch.object(h, "HOME", new_home):
            self.assertEqual(h.task_workspace(state), new_home / "advanced")
            self.assertEqual(h.task_workspace(self.state), self.work)
        self.state["workspace"] = str(old_home / "advanced")
        h.checkpoint(self.root, self.state)
        original = (self.root / "state.json").read_bytes()
        result = self.restart(until="project")
        self.assertEqual(result["workspace"], str(self.work))
        self.assertEqual(next((self.root / "history").glob("*.json")).read_bytes(), original)
        self.assertIn("$cak resume", (self.root / "index.html").read_text(encoding="utf-8"))

    def test_stop_preview_and_repair(self):
        self.assertEqual(self.restart(until="macro")["next"], "dag")
        r = self.restart()
        self.assertEqual(r["status"], "awaiting_review")
        self.assertEqual(r["last_run"]["executed"], ["dag"])
        self.assertIn("task=example&review=Term30", r["review_url"])
        r = self.restart(preview=True)
        self.assertEqual(r["status"], "draft_ready")
        self.assertEqual(r["last_run"]["reused"], list(h.STEPS[:3]))
        self.assertEqual(len(r["outputs"]), 2)
        self.assertEqual(self.restart()["last_run"]["executed"], [])
        for item in r["outputs"]:
            with ZipFile(self.root / item["zip"]) as archive:
                m = json.loads(archive.read("manifest.json"))
                self.assertEqual(list(m["campaigns"]), [self.c])
                self.assertEqual(m["mode"], "draft")
        state = h.choose("example")[1]
        h.artifact(self.root, state, "template", "templates.json").write_bytes(b"broken")
        self.assertEqual(self.restart(preview=True)["last_run"]["executed"], list(h.STEPS[6:]))
        self.assertTrue((self.root / "history").is_dir())
        self.assertIn(
            "$cak resume --task example", (self.root / "index.html").read_text(encoding="utf-8")
        )

    def test_advanced_release_read_boundary(self):
        advanced = self.work / "advanced"
        for k in ("source", "metadata"):
            shutil.copytree(HOME / "advanced" / k, advanced / k)
        shutil.copy2(HOME / "advanced/config.json", advanced / "config.json")
        self.work = advanced
        self.c = "deposit/campaign1"
        self.a = h.Agent(self.work)
        self.addCleanup(self.a.close)
        self.root, self.state = h.create(self.a, self.c, "advanced-test")
        self.release_scenario()

    def test_release_read_boundary(self):
        self.release_scenario()

    def release_scenario(self):
        self.restart(preview=True)
        c = self.c
        x = self.a.inspect(c)
        if x["result"]["issues"]:
            with self.assertRaisesRegex(ValueError, "存在未处理问题"):
                package(self.a.p, c, x["draft"], x["result"], "fixture", None, [])
            # Isolated fixture only. Keep all findings in the synthetic reader input.
            data = dict(
                x["result"],
                issues=[dict(i, reason="TEST FIXTURE ONLY") for i in x["result"]["issues"]],
            )
        else:
            data = x["result"]
        m = package(self.a.p, c, x["draft"], data, "fixture", None, [])
        bid = m["baseline_id"]
        original = Project.get
        key = "published/" + c + "/" + bid
        stub = {"versions/" + c: [dict(id=bid)], key: digest(m), "draft/" + c: x["draft"]}

        def fixture(project, k, default=None):
            if project.root == self.work and k in stub:
                return stub[k]
            return original(project, k, default)

        with patch.object(Project, "get", fixture):
            self.assertEqual(self.restart()["review"][c], "有更新的未发布草稿")
            del stub["draft/" + c]
            r = self.restart()
            self.assertEqual(r["status"], "completed")
            self.assertEqual(r["released"][c]["id"], bid)
            self.assertEqual(r["last_run"]["reused"], ["project", "macro"])
            self.assertEqual(r["last_run"]["executed"], list(h.STEPS[2:]))
            for item in r["outputs"]:
                with ZipFile(self.root / item["zip"]) as archive:
                    manifest = json.loads(archive.read("manifest.json"))
                    self.assertEqual(manifest["mode"], "published")
                    self.assertEqual(manifest["campaigns"][c]["version"], bid)
            self.assertEqual(self.restart()["last_run"]["executed"], [])
            stub[key] = "invalid"
            with self.assertRaisesRegex(ValueError, "基线清单不一致"):
                self.restart()

    def test_failure_and_input_change(self):
        self.restart(until="macro")
        error = patch.object(h, "execute", side_effect=KeyboardInterrupt)
        with error, self.assertRaises(KeyboardInterrupt):
            self.restart()
        self.assertEqual(h.choose("example")[1]["status"], "failed")
        self.assertEqual(self.restart()["last_run"]["executed"], ["dag"])
        (self.work / "source/campaigns/Term30/new.sas").write_text("data work.a; run;")
        self.assertEqual(self.restart()["last_run"]["reused"], [])
        with self.assertRaises(ValueError):
            h.choose("../bad")
        with self.assertRaises(ValueError):
            h.create(self.a, self.c, "example")

    def test_trace_and_truth_boundary(self):
        self.restart()
        x = h.cached(self.root, h.choose("example")[1], "dag", "_analysis.json")[self.c]
        v = h.value_trace(x["report"], "WRK.BASE", "METRIC_WAN")
        self.assertTrue(v["sources"])
        self.assertFalse(h.benchmark(self.c, x, None)["gold"])
        truth = self.work / "fixture.json"
        label = dict(campaign=self.c, revision="mismatch", draft={"sources": {}})
        h.write(truth, label)
        with self.assertRaises(ValueError):
            h.benchmark(self.c, x, truth)
        label["revision"] = x["preview"]
        label["draft"]["sources"][v["value_steps"][0]["step"] + "|" + v["target"]] = {
            "status": "ok",
            "values": ["EXAMPLE@0.OTHER"],
        }
        h.write(truth, label)
        score = h.benchmark(self.c, x, truth)
        self.assertEqual(score["f1"], 0)
        self.assertFalse(score["gold"])


if __name__ == "__main__":
    unittest.main()
