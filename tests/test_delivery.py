"""Delivery regression tests use temporary copies and synthetic baseline boundaries."""

import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from xml.etree import ElementTree as ET
from zipfile import ZipFile

HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME))
from cak.agent import Agent
from cak.baseline import package
from cak.project import digest
from cak.workbook import workbook

from cak.delivery import csv_bytes, generate, make_zip, submit, summary


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for k in ("metadata", "source"):
            shutil.copytree(HOME / "discovery_lab" / k, self.root / k)
        self.agent = Agent(self.root)
        self.addCleanup(self.agent.close)

    def test_two_packages(self):
        archives = generate(self.agent, {})
        for kind, data in archives.items():
            z = ZipFile(io.BytesIO(data))
            m = json.loads(z.read("manifest.json"))
            self.assertFalse(m["execution_verified"])
            self.assertEqual(m["mode"], "draft")
            self.assertEqual(len(m["campaigns"]), 8)
            self.assertEqual(set(z.namelist()), set(m["hashes"]) | {"manifest.json"})
            for k, h in m["hashes"].items():
                self.assertEqual(digest(z.read(k)), h)
                if k.endswith(".xlsx"):
                    with ZipFile(io.BytesIO(z.read(k))) as book:
                        for name in book.namelist():
                            ET.fromstring(book.read(name))
            if kind == "campaign":
                self.assertIn("Campaigns/Term30/execution/main.sas", z.namelist())
                self.assertIn("Campaigns/Term30/standardized.sas", z.namelist())
            else:
                items = json.loads(z.read("Attributes/attribute_catalog.json"))
                wan = [i for i in items if i["name"] == "METRIC_WAN"]
                self.assertEqual(len(wan), 3)
                self.assertEqual(len({i["template"] for i in wan}), 1)
                self.assertEqual(json.loads(z.read("Matching/approved_mapping.json")), [])
                code = z.read("Templates/" + wan[0]["template"] + "/template.sas").decode()
                self.assertIn("&WINDOW_DAYS.", code)
                self.assertNotIn("50000", code)
                self.assertIn('AS_OF_DATE."d', code)

    def test_changed_selection_and_empty_release(self):
        a = self.agent
        self.assertRaises(ValueError, generate, a, dict(mode="published"))
        self.assertRaises(ValueError, submit, a, dict(mode="draft"), "fixture")
        self.assertRaises(
            ValueError,
            a.query,
            dict(action="delivery", kind="campaign", ticket=a.ticket, snapshot="stale"),
        )
        d = a.draft("Term30")
        d["order"] = []
        blob = generate(a, dict(campaign="Term30", draft=d), ("campaign",))["campaign"]
        z = ZipFile(io.BytesIO(blob))
        self.assertNotIn(b"%include", z.read("Campaigns/Term30/execution/main.sas"))

    def test_frozen_baseline(self):
        a = self.agent
        p = a.p
        c = "Term30"
        x = a.inspect(c)
        m = package(p, c, x["draft"], x["result"], "fixture", None, [])
        bid = m["baseline_id"]
        original = p.get
        stubs = {"versions/" + c: [dict(id=bid)], "published/" + c + "/" + bid: digest(m)}
        with patch.object(p, "get", side_effect=lambda k, d=None: stubs.get(k, original(k, d))):
            blob = generate(a, dict(mode="published"))["campaign"]
            z = ZipFile(io.BytesIO(blob))
            self.assertEqual(list(json.loads(z.read("manifest.json"))["campaigns"]), [c])
            data = p.root / "output" / c / bid / "analysis" / "campaign_standardized.sas"
            self.assertEqual(z.read("Campaigns/Term30/standardized.sas"), data.read_bytes())
            with patch("cak.baseline.digest", return_value="invalid"):
                self.assertRaises(ValueError, generate, a, dict(mode="published"))

    def test_local_inbox_only_confirmed(self):
        from types import SimpleNamespace

        kv = {}
        p = SimpleNamespace(get=kv.get, put=kv.__setitem__, audit=lambda *args: None)
        instance = dict(
            id="A",
            name="test",
            entity="Customer",
            keys=["id"],
            formula="sum(v)",
            values={},
            sources=["t.v"],
            template="T",
            members=["u"],
            ready=True,
            basis="first",
            review=dict(confirmed=True, edit=dict(action="link", code="TEST")),
        )
        board = dict(
            campaigns={
                "campaign": dict(
                    version="v1",
                    revision="fixture",
                    gaps=0,
                    candidates=[dict(id="u", keep=True, campaign="campaign")],
                )
            },
            mode="published",
            ticket="fixture",
            templates=[dict(id="T", logic=dict(scope=[]))],
            engine="fixture",
            reference="lab",
            instances=[dict(instance, matches=[]), dict(instance, review=None, matches=[])],
        )
        board["delivery"] = summary(board, p)
        self.assertEqual(board["delivery"]["eligible"], 1)
        request = dict(mode="published", batch=board["delivery"]["batch"])
        with patch("cak.knowledge.snapshot", return_value=board):
            submit(SimpleNamespace(p=p), request, "fixture")
            batch = kv["delivery/" + request["batch"]]
            self.assertEqual(batch["count"], 1)
            self.assertEqual(batch["items"][0]["code"], "TEST")
            board["delivery"] = summary(board, p)
            self.assertRaises(ValueError, submit, SimpleNamespace(p=p), request, "fixture")

    def test_safety(self):
        for bad in ("../foo", "CON/x", "x\\evil", "c:/unsafe"):
            self.assertRaises(ValueError, make_zip, {bad: "invalid"}, {})
        self.assertIn(b"'=4", csv_bytes([{"field": "=4"}]))
        z = ZipFile(io.BytesIO(workbook("测试", "代码|数量", [["=1+2", 1]])))
        s = z.read("xl/worksheets/sheet1.xml")
        self.assertIn(b"=1+2", s)
        self.assertNotIn(b"<f>", s)
