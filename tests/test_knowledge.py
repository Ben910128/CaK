"""All fixtures are generated locally. No application review endpoints are used."""

# ruff: noqa: E402, E501
import copy
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME))
from cak.agent import Agent
from cak.knowledge import record, validate_edit
from cak.matching import conflicts, parse_csv


def by_field(d, f):
    return next(a for a in d["candidates"] if a["field"] == f)


def proposal(a):
    return {
        **{k: a[k] for k in ("entity", "keys", "kind", "name", "keep")},
        "roles": [r["role"] for r in a["rules"]],
    }


class Discovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def agent(self):
        app = Agent(self.root)
        self.addCleanup(app.close)
        return app

    def scripts(self, *examples):
        for i, sql in enumerate(examples):
            f = self.root / "source" / "campaigns" / str(i) / "01_Base.sas"
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(sql, encoding="utf8")
        return self.agent().query({"action": "discover"})

    def lab(self):
        for sub in ("source", "metadata"):
            shutil.copytree(HOME / "discovery_lab" / sub, self.root / sub)
        return self.agent()

    def test_entities_and_composite_grain(self):
        app = self.lab()
        d = app.query({"action": "discover"})["campaigns"]
        for name, entity, keys in [
            ("Monthly", "Customer", ["CUST_ID", "MONTH"]),
            ("Account", "Account", ["ACCOUNT_ID"]),
            ("Contract", "Contract", ["CONTRACT_ID"]),
            ("Term30", "Customer", ["CUST_ID"]),
            ("Term60", "Customer", ["CUST_ID"]),
            ("Term90", "Customer", ["CUSTOMER_NO"]),
        ]:
            p = d[name]["profiles"][d[name]["base"]]
            self.assertEqual((p["entity"], p["keys"]), (entity, keys))
        self.assertEqual(by_field(d["Account"], "BALANCE")["kind"], "Source")
        self.assertEqual(by_field(d["Contract"], "PRINCIPAL")["kind"], "Source")
        self.assertFalse(by_field(d["Implicit"], "REGION")["grain"]["unique"])
        self.assertFalse(by_field(d["Monthly"], "MONTH")["keep"])

    def test_delete_preserves_negative_polarity(self):
        d = self.scripts(
            "data wrk.base;set ods.account; if balance<0 then delete;keep account_id balance;run;"
        )["campaigns"]["0"]
        self.assertIn("NOT (balance<0)", [r["text"] for r in by_field(d, "BALANCE")["rules"]])

    def test_sql_remerge_and_dedup(self):
        d = self.scripts(
            "proc sql;create table wrk.base as select cust_id,account_id,sum(balance) as amt from ods.acct group by cust_id;quit;",
            "proc sort data=ods.customer out=wrk.base nodupkey; by cust_id;run;",
            "proc sql;create table wrk.base as select cust_id,product_id,sum(balance) as amt from ods.acct group by cust_id,product_id;quit;",
        )["campaigns"]
        profiles = [d[str(i)]["profiles"]["WRK.BASE@1"] for i in range(3)]
        self.assertFalse(profiles[0]["unique"])
        self.assertIn("remerge", str(profiles[0]["risks"]))
        self.assertEqual(profiles[1]["keys"], ["CUST_ID"])
        self.assertEqual(profiles[2]["entity"], "Composite")

    def test_implicit_filter_and_fold(self):
        d = self.lab().query({"action": "discover"})["campaigns"]["Implicit"]
        kept = [a for a in d["candidates"] if a["keep"] and a["shape"] == "Implicit"]
        self.assertEqual(len(kept), 2)
        self.assertIn("sum(ODS.ACCOUNT.BALANCE)", [a["formula"] for a in kept])
        self.assertTrue(any("intck" in a["formula"] for a in kept))
        for f in ("TEMP1", "QC_MAX", "CUST_ID"):
            self.assertFalse(by_field(d, f)["keep"])

    def test_nested_exists_and_conditional(self):
        d = self.scripts(
            "proc sql;create table wrk.base as select a.cust_id from ods.customer a where not exists (select 1 from ods.card b where a.cust_id=b.cust_id and b.status='ACTIVE');quit;",
            "proc sql;create table wrk.base as select cust_id,case when dep+fund>=50000 then 1 else 0 end as high_value_flag from ods.customer;quit;",
            "data wrk.base;set ods.txn;by cust_id;if first.cust_id then total_amt=0;total_amt + txn_amt; if last.cust_id; if total_amt>=100000;keep cust_id;run;",
            "proc sql;create table wrk.base as select cust_id from ods.acct group by cust_id having count(distinct acct_id)>=3;quit;",
        )["campaigns"]
        flag = next(a for a in d["0"]["candidates"] if a["shape"] == "Implicit")
        self.assertEqual(flag["kind"], "Flag")
        self.assertIn("ODS.CARD.STATUS='ACTIVE'", flag["formula"])
        self.assertIn("not exists", flag["rules"][0]["text"])
        self.assertTrue(
            any(
                a["shape"] == "Implicit" and "50000" not in a["formula"]
                for a in d["1"]["candidates"]
            )
        )
        self.assertEqual(by_field(d["1"], "HIGH_VALUE_FLAG")["kind"], "Flag")
        amt = by_field(d["2"], "TOTAL_AMT")
        self.assertEqual(amt["shape"], "Intermediate")
        self.assertTrue(amt["keep"])
        self.assertIn("RUNNING_SUM", amt["formula"])
        self.assertIn(
            "count(distinct ODS.ACCT.ACCT_ID)", [a["formula"] for a in d["3"]["candidates"]]
        )

    def test_anti_unification_and_runtime(self):
        b = self.lab().query({"action": "discover"})
        g = next(g for g in b["templates"] if g["name"] == "METRIC_WAN")
        self.assertEqual(g["campaigns"], ["Term30", "Term60", "Term90", "TermCopy"])
        self.assertEqual(len(g["instances"]), 3)
        self.assertEqual(g["parameters"]["WINDOW_DAYS"]["values"], [30, 60, 90])
        self.assertEqual(g["parameters"]["CURRENCY"]["values"], ["CNY", "USD"])
        self.assertEqual(g["parameters"]["AS_OF_DATE"]["kind"], "Runtime")
        self.assertNotIn("50000", str(g["logic"]))
        self.assertTrue(any("CLASS" in r for r in g["risks"]))
        self.assertEqual(
            by_field(b["campaigns"]["Term30"], "METRIC_WAN")["instance"],
            by_field(b["campaigns"]["TermCopy"], "TD_DUE_AMT")["instance"],
        )

    def test_different_aggregates_filters_and_join_do_not_collapse(self):
        sql = "proc sql;create table wrk.base as select cust_id, sum(principal) as amt from ods.term_contract where active='Y' group by cust_id;quit;"
        d = self.scripts(
            sql,
            sql.replace("sum(", "max("),
            sql.replace("active='Y'", "active='N'"),
            sql.replace(" where", " a inner join ods.x b on a.cust_id=b.cust_id where"),
        )["campaigns"]
        self.assertEqual(len({by_field(c, "AMT")["template"] for c in d.values()}), 4)

    def test_advanced_lab(self):
        for sub in ("source", "metadata"):
            shutil.copytree(HOME / "advanced" / sub, self.root / sub)
        shutil.copy(HOME / "advanced" / "config.json", self.root)
        app = self.agent()
        with patch("cak.knowledge.library", return_value=(sample_library(), {})):
            b = app.query({"action": "discover"})
        ds = b["campaigns"]
        self.assertEqual(len(ds), 4)
        self.assertEqual(len({by_field(d, "METRIC_WAN")["template"] for d in ds.values()}), 4)
        d = ds["deposit/campaign1"]
        a = by_field(d, "METRIC_WAN")
        self.assertEqual(a["keys"], ["CUST_ID"])
        self.assertEqual(a["sources"], ["ODS.TERM_CONTRACT.PRINCIPAL"])
        self.assertEqual(a["params"]["WINDOW_DAYS"]["value"], 30)
        self.assertFalse(a["grain"]["unique"])
        self.assertEqual(by_field(d, "DAYS_TO_EVENT")["shape"], "Intermediate")
        self.assertTrue(by_field(d, "DAYS_TO_EVENT")["keep"])
        self.assertTrue(any(r["role"] == "Eligibility" and r["op"] == "HAVING" for r in a["rules"]))
        self.assertTrue(any(r["role"] == "Execution" and r["step"] == "S32" for r in a["rules"]))
        matches = {i["id"]: i for i in b["instances"]}
        self.assertEqual(matches[a["instance"]]["matches"][0]["code"], "LAB_T030")
        self.assertIn("统计窗口不同", matches[a["instance"]]["matches"][1]["risks"])
        region = matches[by_field(d, "REGION")["instance"]]
        self.assertEqual(region["matches"][0]["code"], "LAB_C001")
        self.assertIn("目录属性未上线", region["matches"][1]["risks"])
        self.assertEqual(
            matches[by_field(d, "SEGMENT")["instance"]]["mapping"][0]["target"],
            "DW.CUSTOMER.SEGMENT_ID",
        )
        self.assertFalse(matches[by_field(d, "BRANCH_ID")["instance"]]["mapping"][0]["usable"])

    def test_stage_gates_and_snapshot_invalidation(self):
        app = self.lab()
        # Synthetic in-memory storage isolated from the review service.
        cache = {}
        app.p.put = lambda k, v: cache.__setitem__(k, v)
        app.p.audit = lambda *a: None
        query = dict(action="discover", campaign="Term30")
        b = app.query(query)
        a = by_field(b["campaigns"]["Term30"], "METRIC_WAN")
        x = dict(query, stage="M3", edit=proposal(a), confirm=True, note="test", basis=a["basis"])
        with self.assertRaises(ValueError):
            record(app, x, "Test")
        x["confirm"] = False
        record(app, x, "Test")
        self.assertFalse(next(iter(cache.values()))["confirmed"])
        self.assertEqual(app.query(dict(query, mode="published"))["campaigns"], {})
        x["basis"] = "stale"
        with self.assertRaises(ValueError):
            record(app, x, "Test")
        g = next(g for g in b["templates"] if g["name"] == "METRIC_WAN")
        edit = dict(name="Example", parameters=g["parameters"])
        with self.assertRaises(ValueError):
            validate_edit("M4", g, edit, {"mode": "published"}, True)
        edit["parameters"]["WINDOW_DAYS"]["kind"] = "Fixed"
        with self.assertRaises(ValueError):
            validate_edit("M4", g, edit, b, False)
        with self.assertRaises(ValueError):
            validate_edit("M5", b["instances"][0], dict(action="link", code="bad"), b, False)

    def test_published_workflow_on_synthetic_snapshot(self):
        # Stub the already verified input boundary, journal and decision store.
        app = self.lab()
        c = "Term30"
        x = app.inspect(c)
        base = dict(
            manifest={"baseline_id": "vTEST"},
            schema=dict(columns=app.p.meta, keys=app.p.keys),
            steps=x["result"]["steps"],
            report=x["report"],
            review={"issues": []},
        )
        kv = {}
        audit = []

        class FixtureDB:
            def execute(self, sql):
                if "versions/" in sql:
                    return [("versions/" + c,)]
                return [(k, json.dumps(v)) for k, v in kv.items()]

        db = app.p.db
        self.addCleanup(setattr, app.p, "db", db)
        app.p.db = FixtureDB()
        app.p.get = lambda k, d=None: [{"id": "vTEST"}] if k == "versions/" + c else kv.get(k, d)
        app.p.put = kv.__setitem__
        app.p.audit = lambda *args: audit.append(args)
        q = {"campaign": c, "mode": "published", "action": "discover"}

        def decide(stage, item, edit):
            record(
                app,
                dict(
                    q,
                    stage=stage,
                    edit=edit,
                    confirm=True,
                    note="synthetic test",
                    basis=item["basis"],
                ),
                "Test",
            )
            return app.query(q)

        with (
            patch("cak.knowledge.read", return_value=base),
            patch("cak.knowledge.library", return_value=(sample_library(), {})),
        ):
            b = app.query(q)
            a = by_field(b["campaigns"][c], "METRIC_WAN")
            b = decide("M3", a, proposal(a))
            g = next(t for t in b["templates"] if t["name"] == "METRIC_WAN")
            self.assertTrue(g["ready"])
            spec = copy.deepcopy(g["parameters"])
            spec["WINDOW_DAYS"]["name"] = "HORIZON"
            b = decide("M4", g, dict(name="客户到期本金", parameters=spec))
            inst = next(i for i in b["instances"] if i["name"] == "客户到期本金")
            self.assertTrue(inst["ready"])
            self.assertEqual(inst["values"]["HORIZON"], 30)
            self.assertEqual(inst["id"], a["instance"])
            self.assertRaises(ValueError, decide, "M5", inst, dict(action="link", code="LAB_T060"))
            b = decide("M5", inst, dict(action="link", code="LAB_T030"))
            self.assertTrue(
                next(i for i in b["instances"] if i["id"] == inst["id"])["review"]["confirmed"]
            )
            self.assertEqual(len(audit), 3)
            # A later upstream correction must invalidate both downstream confirmations.
            b = decide("M3", a, dict(proposal(a), name="新口径"))
            self.assertFalse(next(i for i in b["instances"] if i["id"] == inst["id"])["review"])
            self.assertTrue(next(t for t in b["templates"] if t["name"] == "新口径")["ready"])
            self.assertFalse(next(t for t in b["templates"] if t["name"] == "新口径")["review"])
            self.assertEqual(audit[-1][-1]["version"], 2)

    def test_hardcoded_business_dates_do_not_disappear(self):
        s = """proc sql;create table wrk.base as select cust_id,sum(principal) as total
        from ods.term_contract where maturity_dt >= "01JAN2025"d group by cust_id;quit;"""
        d = self.scripts(s, s.replace("2025", "2026"))["campaigns"]
        self.assertNotEqual(
            by_field(d["0"], "TOTAL")["instance"], by_field(d["1"], "TOTAL")["instance"]
        )

    def test_catalog_and_confirmation_constraints(self):
        entry = sample_library()["catalog"][0]
        obj = {"entity": "Account", "keys": ["ACCOUNT_ID"], "ready": True}
        self.assertTrue(conflicts(obj, entry))
        with self.assertRaises(ValueError):
            validate_edit(
                "M5",
                obj,
                {"action": "link", "code": entry["attr_code"]},
                {"mode": "published", "catalog": [entry]},
                True,
            )
        for bad in ("bad,data\n1,2", "attr_code,name_cn,grain,status\nA,N,G,S\nA,M,G,S"):
            with self.assertRaises(ValueError):
                parse_csv("catalog", bad)


def sample_library():
    return {
        k: parse_csv(k, (HOME / "samples" / f).read_text(encoding="utf8"))
        for k, f in [("mapping", "mapping_reviewed.csv"), ("catalog", "attributes.csv")]
    }
