"""Synthetic SFTP, SharePoint sync directory and SAS dictionary export fixtures."""

import csv
import io
import json
import os
import socket
import sys
import tempfile
import unittest
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import control
import harness
from cak.agent import Agent
from cak.workflow import project_action

from cak import intake, metadata


class Remote:
    def __init__(self, path):
        self.root = path
        self.reads = []

    def file(self, path):
        return self.root / path.lstrip("/")

    def lstat(self, path):
        return self.file(path).lstat()

    def listdir_attr(self, path):
        return [
            SimpleNamespace(
                filename=p.name,
                st_mode=p.lstat().st_mode,
                st_mtime=int(p.stat().st_mtime),
                st_size=p.stat().st_size,
            )
            for p in self.file(path).iterdir()
        ]

    def open(self, path, mode):
        self.reads.append(path)
        return self.file(path).open(mode)


def put(p, text):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf8")
    return p


def export(request, tables):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(
        [
            "REQUEST_ID",
            "LIBNAME",
            "MEMNAME",
            "NAME",
            "LABEL",
            "TYPE",
            "LENGTH",
            "FORMAT",
            "INFORMAT",
            "VARNUM",
        ]
    )
    for t, fields in tables.items():
        for i, f in enumerate(fields, 1):
            writer.writerow(
                [
                    request["id"],
                    *t.split("."),
                    f,
                    "金额, RMB",
                    "num",
                    8,
                    "comma12.2",
                    "best.",
                    i,
                ]
            )
    return out.getvalue()


class Intake(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        self.root = base / "project"
        self.meta = control.initialize(
            self.root, SimpleNamespace(sample=False, name="test", depth=1, port=17171)
        )
        self.store = patch.object(harness, "STORE", self.root / ".cak-tasks")
        self.store.start()
        self.addCleanup(self.store.stop)
        self.remote = Remote(base / "server")
        self.folder = self.remote.file("/retail/a1B2c3D4e 活动")
        self.script = put(
            self.folder / "prep/01_base.SAS",
            '%include "/shared/env.inc";\n%let dt=202611;\nproc sql; create table wrk.base as select * from ods.dep_&dt.; quit;',
        )
        put(self.folder / "02_clean.sas", "data out.clean; set wrk.base; run;")
        put(self.folder / "prep/01_base.LOG", "SUCCESS")
        put(self.remote.file("/shared/env.inc"), "%let x=1;")
        self.remote.file("/wealth").mkdir()
        self.logs = base / "SharePoint"
        put(self.logs / "A1B2C3D4E test/prep/01_base.LOG", "SUCCESS")
        self.cfg = intake.settings(
            dict(
                host="example.invalid",
                port=22,
                user="u",
                export="/results",
                password="not-saved",
                roots=[
                    dict(name="retail", path="/retail", kind="code"),
                    dict(name="wealth", path="/wealth", kind="code"),
                    dict(name="shared", path="/shared", kind="includes"),
                    dict(name="sharepoint", path=str(self.logs), kind="logs"),
                    dict(name="skipped", path="/missing", kind="code", enabled=False),
                ],
            )
        )
        intake.save(self.root, "settings", self.cfg)

    def sync(self, **kw):
        return intake.synchronize(
            self.root, self.cfg, self.remote, "a1b2c3d4e", 1, **kw
        )

    def action(self, action, **options):
        with patch.object(intake, "connect", return_value=nullcontext(self.remote)):
            return project_action(
                self.root,
                self.meta,
                dict(action=action, campaign="A1B2C3D4E", id="A1B2C3D4E", **options),
            )

    def inspect(self, c="A1B2C3D4E"):
        a = Agent(self.root)
        try:
            return a.inspect(c)
        finally:
            a.close()

    def test_nine_characters_are_significant(self):
        put(self.remote.file("/wealth/A1B2C3D4F other/foreign.sas"), "")
        put(self.logs / "A1B2C3D4F other/02_clean.log", "SUCCESS")
        self.assertEqual(intake.identifier("a1b2c3d4e"), "A1B2C3D4E")
        result = self.sync()
        self.assertEqual(result["id"], "A1B2C3D4E")
        self.assertEqual(result["logs"], 2)
        self.assertFalse(any("foreign" in path for path in self.remote.reads))

    def test_password_only_and_no_blank_fallback(self):
        fake = MagicMock()
        client = fake.SSHClient.return_value
        with patch.dict(sys.modules, {"paramiko": fake}):
            for blank in ("", None):
                with self.assertRaisesRegex(ValueError, "PASSWORD_REQUIRED"):
                    with intake.connect(self.cfg, blank):
                        self.fail("unexpected connection")
            fake.SSHClient.assert_not_called()
            with intake.connect(self.cfg, " synthetic password "):
                pass
            opts = client.connect.call_args.kwargs
            self.assertEqual(opts["password"], " synthetic password ")
            self.assertEqual(opts["username"], "u")
            self.assertIs(opts["allow_agent"], False)
            self.assertIs(opts["look_for_keys"], False)
            client.close.assert_called_once()

    def test_verified_pin_or_known_hosts_required(self):
        key = SimpleNamespace(asbytes=lambda: b"test fixture")
        fingerprint = intake.host_fingerprint(key)
        self.assertTrue(fingerprint.startswith("SHA256:"))
        with self.assertRaisesRegex(ValueError, "HOST_UNKNOWN"):
            intake.VerifyHost("").missing_host_key(None, "example.invalid", key)
        with self.assertRaisesRegex(ValueError, "HOST_CHANGED"):
            intake.VerifyHost("SHA256:" + "A" * 43).missing_host_key(
                None, "example.invalid", key
            )
        cfg = intake.settings(dict(self.cfg, fingerprint=fingerprint))
        intake.VerifyHost(cfg["fingerprint"]).missing_host_key(
            None, "example.invalid", key
        )
        with self.assertRaisesRegex(ValueError, "指纹"):
            intake.settings(dict(self.cfg, fingerprint="invalid"))

    def test_safe_diagnostics(self):
        fake = SimpleNamespace(
            BadHostKeyException=type("BadHostKeyException", (Exception,), {}),
            BadAuthenticationType=type("BadAuthenticationType", (Exception,), {}),
            AuthenticationException=type("AuthenticationException", (Exception,), {}),
            SSHException=type("SSHException", (Exception,), {}),
            ssh_exception=SimpleNamespace(
                NoValidConnectionsError=type("Unavailable", (Exception,), {})
            ),
        )
        for exc, code in [
            (socket.gaierror(), "DNS"),
            (socket.timeout(), "TIMEOUT"),
            (ConnectionRefusedError(), "REFUSED"),
            (fake.BadHostKeyException(), "HOST_CHANGED"),
            (fake.AuthenticationException("sensitive"), "AUTH_FAILED"),
            (fake.BadAuthenticationType(), "AUTH_METHOD"),
            (fake.SSHException(), "SSH"),
        ]:
            message = intake.connection_error(fake, exc, "ssh", "example.invalid:22")
            self.assertIn("[" + code + "]", message)
            self.assertNotIn("sensitive", message)
        self.assertIn(
            "SFTP_CHANNEL", intake.connection_error(fake, OSError(), "sftp", "server")
        )

    def test_connection_can_run_before_root_configuration(self):
        form = dict(self.cfg, roots=[dict(kind="code", name="", path="")])
        self.assertEqual(self.action("connection", settings=form)["checked"], 0)
        form["roots"][0]["path"] = "/missing"
        with self.assertRaisesRegex(ValueError, "DIRECTORY_MISSING"):
            self.action("connection", settings=form)
        with patch.object(self.remote, "lstat", side_effect=PermissionError()):
            result = self.action("connection", settings=form)
            self.assertEqual(result["checked"], 0)
            self.assertEqual(result["skipped"], ["/missing/"])

    def test_id_disambiguation_and_binding(self):
        put(self.remote.file("/wealth/A1B2C3D4E copy/foreign.sas"), "")
        self.assertEqual(len(self.sync()["candidates"]), 2)
        self.assertEqual(self.remote.reads, [])
        self.sync(choice="/retail/a1B2c3D4e 活动")
        self.assertEqual(self.sync()["changed"], 0)
        with self.assertRaises(ValueError):
            self.sync(choice="/wealth/A1B2C3D4E copy")
        self.assertFalse(any("foreign" in path for path in self.remote.reads))
        self.assertNotIn("not-saved", json.dumps(self.cfg))

    def test_filters_incremental_log_dedup_and_local_edits(self):
        for ext in ("sas7bdat", "csv", "xlsx", "txt", "log.old", "zip", "sas.exe"):
            put(self.folder / ("data." + ext), "secret")
        put(self.logs / "A1B2C3D4E test/ignored.sas", "x")
        result = self.sync()
        self.assertEqual(result["logs"], 2)
        self.assertEqual(len(self.remote.reads), 4)
        self.assertEqual(self.sync()["unchanged"], 5)
        self.assertEqual(len(self.remote.reads), 4)
        x = self.inspect()
        self.assertEqual(len(x["draft"]["order"]), 2)
        log = next(f for f in x["files"] if f["path"].endswith(".SAS"))["logs"]
        self.assertEqual(len(log), 1)
        self.assertEqual(len(log[0]["sources"]), 2)
        self.assertIn("includes/shared/env.inc", x["result"]["resources"])
        dst = self.root / "source/campaigns/A1B2C3D4E/prep/01_base.SAS"
        self.assertEqual(int(dst.stat().st_mtime), int(self.script.stat().st_mtime))
        put(dst, "my changes")
        with self.assertRaisesRegex(ValueError, "本地"):
            self.sync()
        self.assertEqual(dst.read_text(), "my changes")

    def test_archive_and_failed_download(self):
        put(self.folder / "xxx_old.sas", "old")
        self.sync()
        (self.folder / "xxx_old.sas").unlink()
        put(self.script, "data wrk.base;run;")
        with patch.object(self.remote, "open", side_effect=OSError("interrupted")):
            with self.assertRaises(OSError):
                self.sync()
        self.assertEqual(len(self.inspect()["files"]), 3)
        r = self.sync()
        self.assertEqual(r["retired"], 1)
        self.assertEqual(
            len(list((self.root / ".cak/history" / r["batch"]).rglob("*.sas"))), 1
        )
        self.assertEqual(len(self.inspect()["files"]), 2)

    def test_folder_match_and_ambiguous_evidence(self):
        put(self.folder / "other/01_base.SAS", "data out.different; run;")
        put(self.folder / "01_base.log", "SUCCESS")
        self.sync()
        files = self.inspect()["files"]
        other = next(f for f in files if "/other/" in f["path"])
        self.assertFalse(other["logs"])
        self.assertIn("ambiguous", other)
        self.assertEqual(
            next(f for f in files if "/prep/" in f["path"])["logs"][0]["status"],
            "SUCCESS",
        )

    def test_dates_not_automatically_whole_campaign_versions(self):
        put(self.folder / "202606/03_a.sas", "data wrk.a; run;")
        put(self.folder / "202607/04_b.sas", "data wrk.b; run;")
        self.sync()
        self.assertEqual(len(self.inspect()["draft"]["order"]), 4)

    def test_paths_and_names(self):
        for name in ["..", "NUL.sas", "C:abc", "a/b", "x\\z", "a.", "a ", "a?b"]:
            with self.assertRaises(ValueError):
                intake.component(name)
        for value in [
            "A23456",
            "A1B2C3D",
            "A2345678",
            "A123456789",
            "ß12345678",
            "../123456",
        ]:
            with self.assertRaises(ValueError):
                intake.identifier(value)
        for path in ["/", "/tmp/../etc", "../x", "/tmp/'file", "/tmp/&date"]:
            with self.assertRaises(ValueError):
                intake.settings(dict(self.cfg, export=path))
        if os.name != "nt":
            (self.folder / "skip.sas").symlink_to(self.script)
            self.sync()
            self.assertFalse(any("skip" in k for k in self.remote.reads))

    def test_workflow_request_fetch_resume_and_reuse(self):
        initial = self.action("sync", password="transient")["task"]
        self.assertEqual(initial["task"], "A1B2C3D4E")
        self.assertEqual(initial["status"], "awaiting_review")
        req = self.action("prepare")
        self.assertEqual(req["shared"], ["ODS.DEP_202611"])
        self.assertIn("dictionary.columns", req["sas"])
        self.assertIn("('OUT','SEN','WRK')", req["sas"])
        self.assertNotIn("libname wrk", req["sas"].lower())
        put(
            self.remote.file(req["path"]),
            export(
                req,
                {
                    "ODS.DEP_202611": ["CUST_ID", "AMT"],
                    "WRK.BASE": ["CUST_ID", "EXTRA"],
                    "SEN.SMS": ["ID"],
                },
            ),
        )
        result = self.action("fetch")
        self.assertEqual(result["columns"], 5)
        self.assertEqual(result["task"]["task"], initial["task"])
        self.assertEqual(result["absent"], ["OUT"])
        x = self.inspect()
        review = {r["table"]: r for r in x["schema"]}
        self.assertEqual(review["WRK.BASE"]["onlyPhysical"], ["EXTRA"])
        self.assertEqual(review["WRK.BASE"]["onlyCode"], ["AMT"])
        self.assertEqual(review["SEN.SMS"]["columns"][0]["label"], "金额, RMB")
        self.assertEqual(review["OUT.CLEAN"]["inferred"], ["CUST_ID", "AMT"])
        self.assertFalse(self.action("prepare")["shared"])
        self.assertTrue(self.action("prepare", force=True)["shared"])
        put(
            self.root / "source/campaigns/B123456/main.sas",
            "data wrk.base; set ods.dep_202612; run;",
        )
        second = self.inspect("B123456")
        other = {r["table"]: r for r in second["schema"]}
        self.assertFalse(other["WRK.BASE"]["columns"])
        self.assertEqual(other["ODS.DEP_202612"]["status"], "复用")
        self.assertEqual(other["WRK.BASE"]["inferred"], ["CUST_ID", "AMT"])
        self.assertNotIn("SEN.SMS", other)
        self.assertNotIn(
            "transient", json.dumps(intake.load(self.root, "registry", {}))
        )

    def test_invalid_request_and_scope(self):
        self.sync()
        req = self.action("prepare")
        for payload in [
            export(req, {"ODS.OTHER": ["BAD"]}),
            export(req, {"WRK.BASE": ["D", "D"]}),
            export({"id": "foreign"}, {"WRK.BASE": ["ID"]}),
            "",
        ]:
            with self.assertRaises(ValueError):
                self.action("import", csv=payload)
        self.assertFalse((self.root / ".cak/dictionary.json").exists())
        put(self.root / "source/campaigns/A1B2C3D4E/new.sas", "data out.a;run;")
        with self.assertRaisesRegex(ValueError, "变化"):
            self.action("import", csv=export(req, {"WRK.BASE": ["ID"]}))

    def test_refresh_and_offline_launcher(self):
        import subprocess
        import sys

        first = self.action("sync")
        again = self.action("sync")
        self.assertEqual(again["task"]["task"], first["task"]["task"])
        self.assertEqual(again["changed"], 0)
        self.assertEqual(
            again["task"]["last_run"]["reused"], ["project", "macro", "dag"]
        )

        def cli(*args):
            return json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        str(Path(control.__file__)),
                        *args,
                        "--project",
                        str(self.root),
                    ]
                )
            )

        req = cli("prepare", "a1b2c3d4e", "--extra", "local")
        self.assertIn("LOCAL", req["full"])
        file = put(
            self.root / "physical.csv",
            export(req, {"LOCAL.TRX_202611": ["ID"], "WRK.BASE": ["ID"]}),
        )
        self.assertEqual(cli("import", "A1B2C3D4E", "--csv", str(file))["tables"], 2)
        self.assertIn(
            "A1B2C3D4E/LOCAL.TRX_202611", intake.load(self.root, "dictionary", {})
        )
        self.assertEqual(cli("resume", "a1b2c3d4e")["status"], "awaiting_review")
        self.assertEqual(len(cli("list")), 1)

    def test_invalid_libref_and_final_write(self):
        self.sync()
        with self.assertRaises(ValueError):
            self.action("prepare", extra="WORK")
        with self.assertRaises(ValueError):
            self.action("prepare", extra="bad';")
        put(
            self.root / "source/campaigns/A1B2C3D4E/03_final.sas",
            "data wrk.base; x=1; run;",
        )
        req = self.action("prepare")
        self.action(
            "import", csv=export(req, {"WRK.BASE": ["X"], "ODS.DEP_202611": ["AMT"]})
        )
        review = next(s for s in self.inspect()["schema"] if s["table"] == "WRK.BASE")
        self.assertEqual(review["inferred"], ["X"])
        self.assertEqual(review["onlyCode"], [])

    def test_denied_file_and_folder_keep_snapshot_but_exclude_stale_content(self):
        put(self.folder / "private/03.sas", "data wrk.extra; run;")
        self.sync()
        blocked = "/retail/a1B2c3D4e 活动/private"
        denied = "/retail/a1B2c3D4e 活动/02_clean.sas"

        def listdir(client, path):
            if path in (blocked, "/wealth"):
                raise PermissionError()
            return Remote.listdir_attr(client, path)

        def read_file(client, path, mode):
            if path in (denied, "/shared/env.inc"):
                raise PermissionError()
            return Remote.open(client, path, mode)

        with (
            patch.object(
                self.remote,
                "listdir_attr",
                side_effect=lambda p: listdir(self.remote, p),
            ),
            patch.object(
                self.remote,
                "open",
                side_effect=lambda p, m: read_file(self.remote, p, m),
            ),
        ):
            result = self.action("sync", force=True)
        self.assertCountEqual(
            result["skipped"], [denied, blocked + "/", "/shared/env.inc", "/wealth/"]
        )
        self.assertEqual(result["retired"], 0)
        self.assertEqual(result["task"]["task"], "A1B2C3D4E")
        self.assertTrue(
            (self.root / "source/campaigns/A1B2C3D4E/02_clean.sas").is_file()
        )
        self.assertTrue(
            (self.root / "source/campaigns/A1B2C3D4E/private/03.sas").is_file()
        )
        self.assertEqual(len(self.inspect()["files"]), 1)
        self.assertFalse(self.inspect()["result"]["includes"][0]["resolved"])
        self.remote.reads.clear()
        restored = self.sync()
        self.assertFalse(restored["skipped"])
        self.assertIn(denied, self.remote.reads)
        self.assertEqual(len(self.inspect()["files"]), 3)

    def test_all_permissions_denied_preserves_previous_snapshot(self):
        self.sync()
        before = intake.load(self.root, "registry", {})
        with patch.object(self.remote, "open", side_effect=PermissionError()):
            result = self.action("sync", force=True)
        self.assertTrue(result["noScripts"])
        self.assertNotIn("task", result)
        self.assertEqual(before, intake.load(self.root, "registry", {}))
        with patch.object(self.remote, "listdir_attr", side_effect=PermissionError()):
            self.assertEqual(self.action("lookup")["skipped"], ["/retail/", "/wealth/"])
        self.assertEqual(len(self.inspect()["files"]), 2)

    def test_denied_metadata_is_not_imported(self):
        self.sync()
        req = self.action("prepare")
        with patch.object(self.remote, "lstat", side_effect=PermissionError()):
            self.assertEqual(self.action("fetch")["skipped"], [req["path"]])
        self.assertFalse((self.root / ".cak/dictionary.json").exists())

    def test_global_path_rules_nested_macros_and_overrides(self):
        src = self.root / "source"
        original = '%let old=/legacy/lib;\n%include "&old./sub/program.sas";\n%joiner;\n%standalone;'
        for c in ["C1", "C2"]:
            put(src / f"campaigns/{c}/run.sas", original)
        put(
            src / "team/macros/program.sas", '%include "/legacy/lib/shared/helper.inc";'
        )
        put(
            src / "team/shared/helper.inc",
            "%macro joiner;data wrk.base; set ods.a;run;%mend;",
        )
        put(
            src / "team/macros/plain.sas",
            "%macro standalone;data out.final;set wrk.base;run;%mend;",
        )
        put(src / "macros/old.sas", "%macro standalone;data out.old;run;%mend;")
        put(src / "includes/override.sas", "%let test=1;")
        old = self.inspect("C1")
        rows = [
            dict(original="/legacy/lib", target="source/team"),
            dict(original="/legacy/lib/sub/", target="team/macros/"),
        ]
        revision = self.action("mappings")["revision"]
        preview = self.action(
            "previewMapping", sample="/legacy/lib/sub/program.sas", rows=rows
        )
        self.assertEqual(preview["target"], "team/macros/program.sas")
        self.assertTrue(preview["exists"])
        self.assertIsNone(
            self.action("previewMapping", sample="/legacy/library/test.sas", rows=rows)[
                "target"
            ]
        )
        saved = self.action("saveMappings", revision=revision, rows=rows)
        for c in ("C1", "C2"):
            x = self.inspect(c)
            self.assertNotEqual(x["ticket"], old["ticket"])
            self.assertEqual(
                [i["resolved"] for i in x["result"]["includes"]],
                ["team/macros/program.sas", "team/shared/helper.inc"],
            )
            self.assertTrue(all(i["definition"] for i in x["result"]["invocations"]))
            self.assertIn("team/macros/plain.sas", x["result"]["resources"])
            self.assertEqual((src / f"campaigns/{c}/run.sas").read_text(), original)
        with self.assertRaises(ValueError):
            self.action("saveMappings", revision=revision, rows=[])
        a = Agent(self.root)
        try:
            d = a.draft("C1")
            d["resources"]["/legacy/lib/sub/program.sas"] = "includes/override.sas"
            self.assertEqual(
                a.inspect("C1", d)["result"]["includes"][0]["resolved"],
                "includes/override.sas",
            )
        finally:
            a.close()
        self.action("saveMappings", revision=saved["revision"], rows=[])
        self.assertIsNone(self.inspect("C1")["result"]["includes"][0]["resolved"])

    def test_path_mapping_limits(self):
        rev = self.action("mappings")["revision"]
        for bad in [
            "",
            "/etc",
            "source/../secret",
            "source/logs",
            "campaigns/a",
            "C:\\secret",
        ]:
            with self.assertRaises(ValueError):
                self.action(
                    "saveMappings",
                    revision=rev,
                    rows=[dict(original="/old/", target=bad)],
                )
        with self.assertRaises(ValueError):
            self.action(
                "saveMappings",
                revision=rev,
                rows=[dict(original=v, target="macros") for v in ("/LIB", "/lib/")],
            )

    def test_log_is_bounded_and_redacted(self):
        from cak import diagnostics as log

        req = dict(
            action="sync", id="A1B2C3D4E", password="not-for-logs", csv="private data"
        )
        with self.assertRaises(ValueError):
            with log.request_log(self.root, req):
                raise ValueError("[AUTH_FAILED] not-for-logs")
        with patch.object(log, "LIMIT", 1), log.request_log(self.root, req) as event:
            log.summary(event, dict(skipped=["confidential.sas"], changed=3))
        recent = log.recent(self.root)
        self.assertEqual(len(recent["events"]), 2)
        self.assertEqual(recent["events"][0]["level"], "WARN")
        self.assertEqual(recent["events"][0]["skipped"], 1)
        self.assertEqual(recent["events"][1]["code"], "AUTH_FAILED")
        self.assertIn("test_intake.py", recent["events"][1]["trace"])
        for value in ("not-for-logs", "confidential.sas", "private data"):
            self.assertNotIn(value, json.dumps(recent))

    def test_date_scope(self):
        for table in ("ODS.TRX_202612", "ODS.TRX20261201"):
            self.assertEqual(metadata.logical(table), "ODS.TRX")
        for t in (
            "ODS.TRX_202613",
            "ODS.TRX_20260230",
            "WRK.TRX_202601",
            "ODS.TRX_1234",
        ):
            self.assertEqual(metadata.logical(t), t)
