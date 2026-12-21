import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HOME = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HOME))
from cak.agent import Agent
from cak.baseline import read, verify
from cak.project import read_log


class Review(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="CaK 项目 ")
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.a = None
        self.addCleanup(self.close)

    def close(self):
        if self.a:
            self.a.close()
            self.a = None

    def src(self, path, s):
        p = self.root / "source" / path
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(s, encoding="utf8")
        return p

    def load(self):
        self.close()
        self.a = Agent(self.root)
        return self.a

    def demo(self):
        shutil.copytree(HOME / "example" / "source", self.root / "source")
        shutil.copytree(HOME / "example" / "metadata", self.root / "metadata")
        return self.load()

    def sample(self, s, **extras):
        self.src("campaigns/T/00.sas", s)
        for path, t in extras.items():
            self.src(path, t)
        return self.load().inspect("T")["result"]

    def action(self, kind, **kw):
        return self.a.review(
            dict(action=kind, ticket=self.a.ticket, actor="Fixture", campaign="TD", **kw)
        )

    def complete(self):
        a = self.demo()
        for name in ["eligible", "hygiene"]:
            m = next(m for m in a.reg.values() if m["name"] == name)
            self.action("approveMacro", id=m["id"], note="核对业务规则")
            a = self.load()
        x = a.inspect("TD")
        d = x["draft"]
        d["external"] = ["WRK.LAST_TARGET_202610"]
        v = next(v for v in x["result"]["variables"] if v["name"] == "min_bal")
        d["manual"][v["id"]] = "50000"
        y = a.inspect("TD", d)
        self.assertFalse(y["result"]["issues"])
        return y

    def test_confirm_and_lineage(self):
        x = self.complete()
        res = self.action("publish", draft=x["draft"], preview=x["preview"])
        path, m = verify(self.a.p, "TD", res["version"])
        self.assertFalse(m["execution_verified"])
        self.assertEqual(m["actor"], "Fixture")
        self.assertEqual(
            (path / "execution/main.sas").read_text(encoding="utf8").count("%include"), 10
        )
        self.assertEqual(len(list((path / "analysis/macros").glob("*.sas"))), 2)
        self.assertFalse((path / "execution/source/campaigns/TD/xxx02_Balance.sas").exists())
        self.assertFalse(any(x.endswith(".log") for x in m["hashes"]))
        analysis = (path / "analysis/campaign_standardized.sas").read_text(encoding="utf8")
        self.assertIn("where %eligible;  /* => age >= 18 and balance >= 50000", analysis)
        self.assertIn("%hygiene;  /* %hygiene", analysis)
        self.assertIn('where dt = "&biz_dt."  /* biz_dt=20261130 */', analysis)
        self.assertNotIn("unused", analysis)
        self.assertEqual(len(analysis.splitlines()), len(x["result"]["mapping"]))
        answer = read(self.a.p, "TD", "v0001", "WRK.CLEAN", "balance_wan")
        self.assertTrue(any("sum(amount)" in r["original"] for r in answer))
        self.assertIn("50000", answer[1]["resolved"])
        self.src("macros/customer.sas", "%macro changed;1%mend;")
        verify(self.load().p, "TD", "v0001")
        (path / "dag.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "校验失败"):
            verify(self.a.p, "TD", "v0001")

    def test_td_condition_and_delivery_lineage(self):
        x = self.complete()
        self.action("publish", draft=x["draft"], preview=x["preview"])
        baseline = read(self.a.p, "TD", "v0001")
        self.assertEqual(x["report"], baseline["report"])
        self.assertEqual(x["result"]["standardized"], baseline["standardized"])
        steps = baseline["steps"]
        conditions = {x["kind"]: x["depends"] for x in steps[1]["conditions"]}
        self.assertEqual(conditions["WHERE"][0]["field"], "DT")
        self.assertEqual(conditions["HAVING"][0]["field"], "AMOUNT")
        self.assertEqual(conditions["GROUP BY"][0]["field"], "CUST_ID")
        for channel in ("FILE:email_RETAIL.txt", "FILE:sms.txt"):
            fields = [x["field"] for x in baseline["report"]["attributes"] if x["table"] == channel]
            self.assertEqual(fields, ["CUST_ID"])
            self.assertEqual(
                read(self.a.p, "TD", "v0001", channel, "CUST_ID")[0]["field"], "CUST_ID"
            )

    def test_draft_rebuild_follows_selection(self):
        a = self.demo()
        first = a.inspect("TD")
        d = first["draft"]
        key = next(v["id"] for v in first["result"]["variables"] if v["name"] == "min_bal")
        d["manual"][key] = "50000"
        before = a.inspect("TD", d)
        self.assertIn("50000", before["result"]["standardized"])
        self.assertIn("ODS.DEPOSIT", {e["source"]["table"] for e in before["report"]["fields"]})
        d["order"][2] = "campaigns/TD/02_Balance_v2.sas"
        d["manual"][key] = "80000"
        after = a.query(dict(action="inspect", campaign="TD", draft=d))
        self.assertNotEqual(before["preview"], after["preview"])
        self.assertIn("ods.deposit_hist", after["result"]["standardized"])
        self.assertNotIn("50000", after["result"]["standardized"])
        bal = next(x for x in after["report"]["attributes"] if x["field"] == "BALANCE")
        self.assertEqual(bal["depends"][0]["table"], "ODS.DEPOSIT_HIST")
        self.assertTrue(any("80000" in t["expression"] for t in bal["conditions"]))
        d["order"].pop()
        d["order"][1:3] = reversed(d["order"][1:3])
        final = a.inspect("TD", d)
        self.assertNotIn("09_SMS", final["result"]["standardized"])
        self.assertFalse(any(x["table"] == "FILE:sms.txt" for x in final["report"]["attributes"]))
        self.assertEqual(final["report"]["attributes"][0]["node"], 1)
        self.assertEqual(final["report"]["attributes"][0]["table"], "WORK.BAL")
        self.assertTrue(final["result"]["issues"])
        self.assertEqual(a.inspect("TD")["preview"], first["preview"])
        self.assertFalse(a.p.history())
        self.assertFalse((self.root / "output/TD").exists())

    def test_stale(self):
        x = self.demo().inspect("TD")
        ticket = x["ticket"]
        self.action("save", draft=x["draft"])
        with self.assertRaises(ValueError):
            self.load().review(
                dict(action="save", draft=x["draft"], campaign="TD", actor="test", ticket=ticket)
            )
        self.assertEqual(len(self.a.p.history()), 1)

    def test_business_scope_and_shared_resources(self):
        (self.root / "config.json").write_text('{"campaign_depth": 2}', encoding="utf8")
        self.src("common/libname/setup.sas", "%let region=EAST;")
        self.src("common/macros/filter.sas", "%macro filter;age >= 18%mend;")
        for business in ("deposit", "wealth"):
            name = business + "/same"
            self.src("campaigns/" + name + "/01.sas",
                     '%include "setup.sas";proc sql;create table wrk.base as '
                     'select age from ods.' + business + ' where %filter;quit;')
            self.src("logs/" + name + "/nov/01.log", "SUCCESS")
            self.src("campaigns/" + name + "/archive/old.sas", "data bad;run;")
            meta = self.root / "metadata/campaign_base" / name
            meta.mkdir(parents=True)
            (meta / "base.csv").write_text("table,column\nwrk.base,age\n", encoding="utf8")
        a = self.load()
        self.assertEqual(a.p.campaigns, ["deposit/same", "wealth/same"])
        for c in a.p.campaigns:
            x = a.inspect(c)
            self.assertEqual(x["draft"]["order"], ["campaigns/" + c + "/01.sas"])
            self.assertEqual(a.p.meta[c + "/WRK.BASE"], ["AGE"])
            self.assertEqual(x["result"]["invocations"][0]["expression"], "age >= 18")
            self.assertEqual(x["result"]["includes"][0]["resolved"], "common/libname/setup.sas")
            self.assertEqual(x["files"][0]["logs"][0]["path"], "logs/" + c + "/nov/01.log")

    def test_keep_drop_and_export_options(self):
        result = self.sample("""
            data work.raw; cust_id=1; amount=2; priority=3; run;
            data work.filtered; set work.raw; drop amount; run;
            data wrk.base; set work.filtered; keep cust_id; run;
            proc export data=wrk.base outfile="contacts.xlsx" dbms=xlsx replace;
             sheet="contacts"; putnames=yes; run;
        """)
        report = self.a.inspect("T")["report"]
        fields = lambda t: {v["field"] for v in report["attributes"] if v["table"] == t}
        self.assertEqual(fields("WORK.FILTERED"), {"CUST_ID", "PRIORITY"})
        self.assertEqual(fields("WRK.BASE"), {"CUST_ID"})
        self.assertEqual(fields("FILE:contacts.xlsx"), {"CUST_ID"})
        self.assertIn("FILE:contacts.xlsx", result["nodes"][0]["outputs"])

    def test_lettered_cross_file_base_and_frozen_parent(self):
        self.src("campaigns/T/A_base.sas", "data wrk.base; metric=60000; run;")
        self.src("campaigns/T/B_fix.sas", "data wrk.base; set wrk.base; wan=metric/10000; run;")
        self.src("campaigns/T/C_clean.sas", "data wrk.clean; set wrk.base; run;")
        x = self.load().inspect("T")
        self.assertEqual([Path(k).name[0] for k in x["draft"]["order"]], list("ABC"))
        nodes = {(e["src"],e["dst"],e["label"]) for e in x["result"]["edges"] if e["kind"]=="DATA"}
        self.assertEqual(nodes, {(0,1,"WRK.BASE@1"),(1,2,"WRK.BASE@2")})
        wan = next(a for a in x["report"]["attributes"] if a["table"]=="WRK.CLEAN" and a["field"]=="WAN")
        self.assertEqual(wan["depends"][0]["version"],"WRK.BASE@2")

    def test_no_publish_on_issue(self):
        x = self.demo().inspect("TD")
        with self.assertRaisesRegex(ValueError, "未处理"):
            self.action("publish", draft=x["draft"], preview=x["preview"])
        self.assertFalse((self.root / "output/TD").exists())

    def test_changed_after_review(self):
        x = self.complete()
        self.src("campaigns/TD/04_Base.sas", "%let test=1;")
        with self.assertRaisesRegex(ValueError, "审批期间"):
            self.action("publish", draft=x["draft"], preview=x["preview"])

    def test_candidates(self):
        x = self.demo().inspect("TD")
        self.assertTrue(x["draft"]["order"][2].endswith("02_Balance.sas"))
        self.assertFalse(any("xxx" in s for s in x["draft"]["order"]))
        self.assertEqual(x["draft"]["run"], "2026-11-30")
        variables = x["result"]["variables"]
        self.assertEqual(next(v["nodes"] for v in variables if v["name"] == "min_bal"), [2, 4, 6])
        self.assertEqual(
            [v["value"] for v in variables if v["name"] == "month"], ["202611", "202610"]
        )

    def test_failed_logs(self):
        self.assertEqual(
            read_log("logs/X/a.log", "ERROR 180-322: bad\nNOTE: Step completed successfully.", 0)[
                "status"
            ],
            "FAILED",
        )
        self.assertEqual(read_log("logs/X/a.log", "NOTE: read 3 rows", 0)["status"], "UNKNOWN")

    def test_ordered_include(self):
        r = self.sample(
            '%let x=ONE;\n%include "/shared/include/a.sas";\n%let x=TWO;\n%include "/shared/include/a.sas";',
            **{"includes/a.sas": "data wrk.out_&x.;set ods.src_&x.;run;"},
        )
        self.assertEqual(r["nodes"][0]["outputs"], ["WRK.OUT_ONE", "WRK.OUT_TWO"])
        self.assertEqual(len(r["includes"]), 2)
        self.assertEqual(len(r["resources"]), 1)

    def test_nested_fragment(self):
        r = self.sample(
            '%include "/shared/macros/a.sas";\n%let min=23;\nproc sql;create table wrk.base as select a from ods.source where %test(limit=&min.);quit;',
            **{
                "macros/a.sas": "%macro test(limit=); %age(&limit.) and x=1 %mend; %macro age(n); age>=&n. %mend;"
            },
        )
        self.assertEqual([x["name"] for x in r["invocations"]], ["test", "age"])
        self.assertIn("age>=23 and x=1", r["standardized"])

    def test_explicit_macro(self):
        r = self.sample(
            "%macro filter(input=,output=);data &output.;set &input.;run;%mend;\n%filter(input=work.src,output=wrk.base);"
        )
        self.assertEqual(r["nodes"][0]["outputs"], ["WRK.BASE"])
        self.assertEqual(r["nodes"][0]["inputs"], ["WORK.SRC"])
        self.assertTrue(any(q["block"] for q in r["issues"]))

    def test_cycle(self):
        r = self.sample(
            '%include "/shared/include/a.sas";',
            **{"includes/a.sas": '%include "/shared/include/a.sas";'},
        )
        self.assertTrue(any("循环" in q["message"] for q in r["issues"]))

    def test_dynamic(self):
        r = self.sample("%macro f;%if &x. %then %do;data wrk.base;set work.bad;run;%end;%mend;%f;")
        self.assertFalse(r["nodes"][0]["outputs"])
        self.assertTrue(any("动态宏" in q["message"] for q in r["issues"]))

    def test_lexical_boundaries(self):
        r = self.sample(
            "/* &ghost. */\ndata wrk.base;\nx='&quoted.';\ndatalines;\n&hidden. &notreal.\n;\nrun;"
        )
        self.assertEqual(r["variables"], [])
        self.assertIn("&hidden. &notreal.", r["standardized"])
        self.assertEqual(len(r["comments"]), 1)

    def test_conflict_and_override(self):
        r = self.sample(
            "data wrk.base;set ods.in_&dt.;run;",
            **{
                "logs/T/00.log": "SYMBOLGEN: Macro variable DT resolves to A\nSYMBOLGEN: Macro variable DT resolves to B"
            },
        )
        self.assertTrue(r["variables"][0]["conflict"])
        d = self.a.draft("T")
        d["manual"][r["variables"][0]["id"]] = "C"
        self.assertEqual(self.a.inspect("T", d)["result"]["nodes"][0]["inputs"], ["ODS.IN_C"])

    def test_versions(self):
        for i, s in enumerate(
            [
                "data work.x;set ods.a;run;",
                "data work.y;set work.x;run;",
                "data work.x;set ods.b;run;",
                "data wrk.base;set work.x;run;",
            ]
        ):
            self.src("campaigns/T/" + str(i) + ".sas", s)
        r = self.load().inspect("T")["result"]
        self.assertEqual(
            [(e["src"], e["dst"]) for e in r["edges"] if e["kind"] == "DATA"], [(0, 1), (2, 3)]
        )
        self.assertIn((1, 2), [(e["src"], e["dst"]) for e in r["edges"] if e["kind"] == "STATE"])

    def test_isolate_runs(self):
        x = self.complete()
        d = x["draft"]
        d["run"] = "2026-10-31"
        v = next(
            v for v in self.a.inspect("TD", d)["result"]["variables"] if v["name"] == "min_bal"
        )
        self.assertIsNone(v["value"])

    def test_secret(self):
        r = self.sample('%let password=private;\ndata wrk.base;set ods.source; x="&password.";run;')
        self.assertIsNone(r["variables"][0]["value"])
        self.assertFalse("password=private" in json.dumps(r["references"]))

    def test_paths(self):
        r = self.sample('%include "/other/path/setup.sas";', **{"includes/setup.sas": "%let x=1;"})
        self.assertFalse(r["resources"])
        self.assertTrue(any("绑定" in i["message"] for i in r["issues"]))

    def test_recommend_producer_before_reader(self):
        self.src("campaigns/T/01.sas", "data wrk.base; set work.raw; run;")
        self.src("campaigns/T/02.sas", "data work.raw;set ods.src;run;")
        r = self.load().inspect("T")["result"]
        self.assertTrue(r["nodes"][0]["path"].endswith("02.sas"))
        self.assertFalse(r["issues"])

    def test_derived_parameter(self):
        self.src("campaigns/T/01.sas", "%let x=abc;\n%let y=tbl_&x.;")
        self.src("campaigns/T/02.sas", "data wrk.base; set ods.&y.;run;")
        x = self.load().inspect("T")
        v = x["result"]["variables"][0]
        self.assertEqual(v["nodes"], [0, 1])
        d = x["draft"]
        d["manual"][v["id"]] = "XYZ"
        self.assertEqual(self.a.inspect("T", d)["result"]["nodes"][1]["inputs"], ["ODS.TBL_XYZ"])

    def test_identical_file_names_in_snapshots(self):
        for month in ("202601", "202602"):
            self.src("campaigns/T/" + month + "/01.sas", f"%let m={month};")
        self.src("logs/T/202601/01.log", "NOTE: Step completed successfully.")
        self.assertEqual(self.load().draft("T")["snapshot"], "202601")

    def test_draft_retained_on_alternative(self):
        x = self.demo().inspect("TD")
        d = x["draft"]
        d["order"][2] = "campaigns/TD/02_Balance_v2.sas"
        self.action("save", draft=d)
        self.assertEqual(self.load().draft("TD"), d)
        self.assertFalse((self.root / "output/TD").exists())

    def test_comment_retained_separately(self):
        r = self.sample("/* data junk;set x;run; */\n/* 业务条件 */\ndata wrk.base;set ods.a;run;")
        self.assertNotIn("junk", r["standardized"])
        self.assertIn("业务条件", r["standardized"])
        self.assertEqual(r["comments"][0]["kind"], "disabled_code")

    def test_local_shadowing(self):
        r = self.sample(
            "%let month=202611;\n%macro f; %local month; %let month=202609; data work.x; set ods.t_&month.;run; %mend;\n%f;\ndata wrk.base;set ods.t_&month.;run;"
        )
        self.assertEqual(r["nodes"][0]["inputs"], ["ODS.T_202609", "ODS.T_202611"])

    def test_fragment_line(self):
        x = self.complete()
        a = next(j for j in x["result"]["invocations"] if j["name"] == "eligible")
        self.assertEqual(a["line"], 6)


if __name__ == "__main__":
    unittest.main()
