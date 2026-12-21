"""Project inventory, log evidence, candidates and local revision storage."""

import csv
import hashlib
import io
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

VERSION = "1.0"
SHARED = ("macros/", "includes/", "common/macros/", "common/libname/")
DEFAULT = dict(
    encoding="auto",
    paths={"/shared/macros/": "macros/", "/shared/include/": "includes/"},
    logs={},
    project_id="LOCAL",
    macro_search=["macros/", "common/macros/"],
)


def now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def encode(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, indent=2)


def digest(x):
    return hashlib.sha256(x if isinstance(x, bytes) else encode(x).encode()).hexdigest()


def natural(path):
    return [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)", path)]


def stage(path):
    for s, p in [
        ("环境", "setup|config|init|libname|parameter"),
        ("渠道", "deliver|export|sms|email|channel|output|mail|渠道"),
        ("质检", r"(^|[\W_\d])qc\b|quality|质检"),
        ("预统计", "pre.?count|pre_count|预统计"),
        ("清洗", "hygiene|clean|清洗"),
        ("基础客群", "base|客群"),
    ]:
        if re.search(p, Path(path).stem, re.I):
            return s
    return "数据准备"


def decode(data, enc="auto"):
    if enc != "auto":
        return data.decode(enc).lstrip("\ufeff")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16")
    for e in ["utf-8-sig", "gb18030", "cp1252"]:
        try:
            return data.decode(e)
        except UnicodeError:
            pass
    raise ValueError("无法识别文件编码，请在 config.json 设置 encoding")


def clean_key(path):
    name = Path(path).stem.lower()
    return re.sub(r"(?:[ _.-]+(?:v(?:er)?\d+|new|old|bak|copy|final|20\d{4,6}))+$", "", name)


def snapshot(path, depth=1):
    parts = path.split("/")[1+depth:-1]
    for i, p in enumerate(parts):
        if re.fullmatch(r"(?:20\d{2}[-_]?\d{2}(?:[-_]?\d{2})?|v\d+|batch[_-]?\w+)", p, re.I):
            return "/".join(parts[: i + 1])
    return ""


def read_log(path, text, stamp):
    failed = bool(
        re.search(
            r"^\s*(?:ERROR(?:\s+[\d-]+)?\s*[:：]|错误[:：]|.*stopped processing this step because of errors)",
            text,
            re.M | re.I,
        )
    )
    success = bool(
        re.search(
            r"(?im)^\s*(?:NOTE:\s*(?:.*(?:completed successfully|successfully completed)|The SAS System used|SAS Institute Inc. .*terminated)|(?:JOB\s+)?SUCCESS\s*$)",
            text,
        )
    )
    status = "FAILED" if failed else "SUCCESS" if success else "UNKNOWN"
    dates = re.findall(r"(?<!\d)(20\d\d)[-_./]?([01]\d)[-_./]?([0-3]\d)(?!\d)", path)
    run = (
        Path(path).parent.name
        if len(path.split("/")) > 2
        else ("-".join(dates[-1]) if dates else "默认批次")
    )
    evidence = []
    for j, l in enumerate(text.splitlines(), 1):
        m = re.search(r"(?i)SYMBOLGEN:\s*Macro variable\s+(\w+)\s+resolves to\s*(.*)", l)
        if m:
            evidence.append(dict(name=m[1].lower(), value=m[2].strip(), line=j, path=path))
    return dict(
        path=path,
        run=run,
        status=status,
        stamp=stamp,
        rank=[
            int("".join(dates[-1]))
            if dates
            else int(datetime.fromtimestamp(stamp / 1e9).strftime("%Y%m%d")),
            stamp,
        ],
        evidence=evidence,
        stem=re.sub(r"[_ .-]+20\d{6}(?:[_-]\d+)?$", "", Path(path).stem.lower()).removesuffix(
            ".sas"
        ),
    )


class Project:
    def __init__(self, root):
        self.root = Path(root).resolve()
        for d in [
            "source/campaigns",
            "source/macros",
            "source/includes",
            "source/logs",
            "metadata/source_tables",
            "metadata/campaign_base",
            "knowledge",
            "output",
            "proposals",
        ]:
            p = self.root / d
            if self.root not in p.resolve().parents:
                raise ValueError("目录越界")
            p.mkdir(parents=True, exist_ok=True)
        cfg = self.root / "config.json"
        if not cfg.exists():
            cfg.write_text(encode(DEFAULT), encoding="utf-8")
        self.cfg = {**DEFAULT, **json.loads(cfg.read_text(encoding="utf-8-sig"))}
        self.depth = self.cfg.get("campaign_depth", 1)
        if type(self.depth) is not int or not 1 <= self.depth <= 10:
            raise ValueError("campaign_depth 应为 1 到 10 的整数")
        self.db = sqlite3.connect(
            self.root / "knowledge" / "code_knowledge.db", timeout=15, check_same_thread=False
        )
        self.db.executescript("""
        create table if not exists kv (k text primary key, v text not null);
        create table if not exists history (id integer primary key, entry text not null);
        """)
        self.files = {}
        self.blocked = []
        self.logs = {}
        self.meta = {}
        self.keys = {}
        self.warnings = []
        self.proposals = {}
        self.scan()

    def get(self, key, default=None):
        row = self.db.execute("select v from kv where k=?", (key,)).fetchone()
        return json.loads(row[0]) if row else default

    def put(self, key, val):
        self.db.execute("insert or replace into kv values (?,?)", (key, encode(val)))

    def audit(self, actor, action, subject, details):
        self.db.execute(
            "insert into history(entry) values (?)",
            (
                encode(
                    dict(time=now(), actor=actor, action=action, subject=subject, details=details)
                ),
            ),
        )

    def history(self):
        return [
            json.loads(row[0])
            for row in self.db.execute("select entry from history order by id desc limit 200")
        ]

    def scan(self):
        self.hashes = {}
        for dirname in ("source", "metadata", "proposals"):
            root = self.root / dirname
            for p in sorted(root.rglob("*")):
                if not p.is_file() or p.is_symlink() or root not in p.resolve().parents:
                    continue
                key = p.relative_to(root).as_posix()
                ext = p.suffix.lower()
                if dirname == "source":
                    if key.startswith("logs/"):
                        if ext not in (".log", ".txt"):
                            continue
                    elif ext not in (".sas", ".inc") or not key.startswith(
                        ("campaigns/",) + SHARED
                    ):
                        continue
                elif ext != (".csv" if dirname == "metadata" else ".json"):
                    continue
                data = p.read_bytes()
                rev = digest(data)
                stamp = p.stat().st_mtime_ns
                self.hashes[dirname + "/" + key] = [rev, stamp]
                try:
                    txt = (
                        decode(data, self.cfg["encoding"] if dirname == "source" else "auto")
                        .replace("\r\n", "\n")
                        .replace("\r", "\n")
                    )
                    if dirname == "proposals":
                        item = json.loads(txt)
                        self.proposals[item["id"]] = item
                    elif dirname == "metadata":
                        for row in csv.DictReader(io.StringIO(txt)):
                            r = {
                                k.lower().strip(): v.strip().upper()
                                for k, v in row.items()
                                if k and v
                            }
                            table = r.get("table") or r.get("table_name") or r.get("memname")
                            col = r.get("column") or r.get("column_name") or r.get("name")
                            if not table or not col:
                                raise ValueError("CSV 缺少 table,column")
                            if r.get("libname") and "." not in table:
                                table = r["libname"] + "." + table
                            prefix = (
                                "/".join(key.split("/")[1:1+self.depth]) + "/"
                                if key.startswith("campaign_base/") and key.count("/") > self.depth
                                else ""
                            )
                            self.meta.setdefault(prefix + table, []).append(col)
                            if r.get("primary_key", r.get("is_key", "")) in ("1", "Y", "TRUE", "PK"):
                                self.keys.setdefault(prefix + table, []).append(col)
                    elif key.startswith("logs/"):
                        self.logs[key] = read_log(key, txt, stamp)
                    else:
                        self.files[key] = dict(
                            path=key, rev=rev, stamp=stamp, text=txt, stage=stage(key)
                        )
                except (UnicodeError, ValueError, KeyError, TypeError) as e:
                    self.warnings.append(key + " · " + str(e))
                    if key.startswith("campaigns/"):
                        self.blocked.append(key)
        self.campaigns = sorted(
            {
                "/".join(k.split("/")[1:1+self.depth])
                for k in self.files
                if k.startswith("campaigns/") and k.count("/") > self.depth and k.lower().endswith(".sas")
            },
            key=natural,
        )
        self.scanid = digest([self.cfg, self.hashes, VERSION])

    def inventory(self, c):
        if c not in self.campaigns:
            raise ValueError("Campaign 不存在")
        prefix = "logs/" + self.cfg["logs"].get(c, c).strip("/") + "/"
        logs = [v for k, v in self.logs.items() if k.startswith(prefix)]
        files = []
        for k, f in self.files.items():
            if not k.startswith("campaigns/" + c + "/") or not k.lower().endswith(".sas"):
                continue
            matching = [l for l in logs if l["stem"] == Path(k).stem.lower()]
            snap = snapshot(k, self.depth)
            if snap:
                label = re.sub(r"[^a-z0-9]", "", snap.split("/")[-1].lower())
                matching = [
                    l for l in matching if label in re.sub(r"[^a-z0-9]", "", l["path"].lower())
                ]
            files.append(
                dict(
                    path=k,
                    rev=f["rev"],
                    stage=f["stage"],
                    snapshot=snap,
                    obsolete=bool(
                        re.search(
                            r"(?i)xxx|(?:^|/)archive(?:[/_. -]|$)|(?:^|[/_. -])(?:obsolete|backup|废弃)(?:[/_. -]|$)",
                            k[len("campaigns/" + c + "/"):],
                        )
                    ),
                    group=clean_key(k),
                    stamp=f["stamp"],
                    modified=datetime.fromtimestamp(f["stamp"] / 1e9).isoformat(timespec="seconds"),
                    logs=sorted(matching, key=lambda l: l["stamp"], reverse=True),
                )
            )
        # Separate same-named programs in independent subdirectories.
        for f in files:
            folder = f["path"][len("campaigns/" + c + "/"):].rpartition("/")[0]
            f["group"] = folder.replace(f["snapshot"], "", 1).strip("/") + "/" + f["group"]
        return sorted(files, key=lambda f: natural(f["path"])), logs

    def recommend(self, c, snap=None, run=None):
        files, logs = self.inventory(c)

        def score(f):
            successes = [
                l["rank"]
                for l in f["logs"]
                if l["status"] == "SUCCESS" and (not run or l["run"] == run)
            ]
            return (bool(successes), max(successes or [0]), f["stamp"])

        usable = [f for f in files if not f["obsolete"]]
        # Avoid scheduling a locally included file twice. It remains available for selection.
        from .sas import mask

        helpers = set()
        for f in usable:
            k = f["path"]
            text = mask(self.files[k]["text"])[1]
            for hit in re.finditer(r'(?i)%inc(?:lude)?\s+"([^"&]+)"', text):
                target = hit[1].replace("\\", "/")
                for path in (k.rpartition("/")[0] + "/" + target, "campaigns/" + c + "/" + target):
                    if path in self.files and path != k:
                        helpers.add(path)
        usable = [f for f in usable if f["path"] not in helpers]
        if snap is None:
            options = [f for f in usable if f["snapshot"]]
            snap = max(options, key=score)["snapshot"] if options else ""
        groups = {}
        for f in usable:
            if f["snapshot"] in ("", snap):
                groups.setdefault(f["group"], []).append(f)

        def order(f):
            path = f["path"][len("campaigns/" + c + "/"):].replace(f["snapshot"], "", 1).lstrip("/")
            stages = ["环境", "数据准备", "基础客群", "清洗", "预统计", "质检", "渠道"]
            return (
                (0, natural(path))
                if re.match(r"(?i)^(?:\d+|[a-z][_. -])", path)
                else (1, stages.index(f["stage"]), natural(path))
            )

        choices = sorted([max(g, key=score) for g in groups.values()], key=order)
        seen = set()
        paths = []
        for f in choices:
            if f["rev"] not in seen:
                paths.append(f["path"])
                seen.add(f["rev"])
        if run is None:
            run = max(
                [l for f in choices for l in f["logs"]],
                key=lambda l: (l["status"] == "SUCCESS", l["rank"]),
                default={},
            ).get("run", "")
        return dict(
            order=paths,
            run=run,
            snapshot=snap,
            manual={},
            external=[],
            resources={},
            accepted={},
            overrides={},
            constraints=[],
        )
