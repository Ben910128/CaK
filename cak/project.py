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
    parts = path.split("/")[1 + depth : -1]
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
        self.details = {}
        self.origins = {}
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
        from .intake import load
        from .metadata import column, logical

        self.hashes = {}
        registry = load(self.root, "registry", {})
        self.skipped = {entry["campaign"]: entry.get("skipped", [])
                        for entry in registry.get("campaigns", {}).values()}
        self.shared_skipped = registry.get("shared_skipped", [])
        self.managed = {entry["campaign"] for entry in registry.get("campaigns", {}).values()}
        from .paths import configure
        configure(self, registry)
        for dirname in ("source", "metadata", "proposals"):
            root = self.root / dirname
            for p in sorted(root.rglob("*")):
                if not p.is_file() or p.is_symlink() or root not in p.resolve().parents:
                    continue
                key = p.relative_to(root).as_posix()
                ext = p.suffix.lower()
                if dirname == "source":
                    if registry.get("files", {}).get(key, {}).get("unavailable"):
                        continue
                    if key.startswith("logs/") or (key.startswith("campaigns/") and ext == ".log"):
                        if ext not in (".log", ".txt"):
                            continue
                    elif ext not in (".sas", ".inc") or not key.startswith(
                        ("campaigns/",) + self.shared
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
                                "/".join(key.split("/")[1 : 1 + self.depth]) + "/"
                                if key.startswith("campaign_base/") and key.count("/") > self.depth
                                else ""
                            )
                            info = column({k.strip().lower(): v for k, v in row.items() if k})
                            info["name"] = col
                            self.details.setdefault(prefix + table, []).append(info)
                            self.meta.setdefault(prefix + table, []).append(col)
                            if r.get("primary_key", r.get("is_key", "")) in (
                                "1",
                                "Y",
                                "TRUE",
                                "PK",
                            ):
                                self.keys.setdefault(prefix + table, []).append(col)
                    elif key.startswith("logs/") or (
                        key.startswith("campaigns/") and ext == ".log"
                    ):
                        self.logs[key] = dict(read_log(key, txt, stamp), rev=rev, sources=[key])
                    else:
                        self.files[key] = dict(
                            path=key, rev=rev, stamp=stamp, text=txt, stage=stage(key)
                        )
                except (UnicodeError, ValueError, KeyError, TypeError) as e:
                    self.warnings.append(key + " · " + str(e))
                    if key.startswith("campaigns/") and ext in (".sas", ".inc"):
                        self.blocked.append(key)
        for table in sorted(self.details):
            alias = logical(table)
            if (
                "/" not in table
                and alias != table
                and (alias not in self.details or alias in self.origins)
            ):
                self.origins[alias] = table
                self.details[alias] = self.details[table]
                self.meta[alias] = self.meta[table]
        cache = load(self.root, "dictionary", {})
        if cache:
            self.hashes[".cak/dictionary.json"] = [digest(cache), 0]
        for key, entry in cache.items():
            self.details[key] = entry["columns"]
            self.origins[key] = entry["table"]
            self.meta[key] = [f["name"] for f in entry["columns"]]
        self.campaigns = sorted(
            {
                "/".join(k.split("/")[1 : 1 + self.depth])
                for k in self.files
                if k.startswith("campaigns/")
                and k.count("/") > self.depth
                and k.lower().endswith(".sas")
            },
            key=natural,
        )
        self.scanid = digest([self.cfg, self.hashes, VERSION])

    def inventory(self, c):
        if c not in self.campaigns:
            raise ValueError("Campaign 不存在")
        prefix = "logs/" + self.cfg["logs"].get(c, c).strip("/") + "/"
        code = "campaigns/" + c + "/"
        logs = []
        for key, log in self.logs.items():
            if key.startswith((prefix, code)):
                relative = key[len(code if key.startswith(code) else prefix) :]
                item = dict(log, relative=relative, sources=[key])
                if c in self.managed or key.startswith(code):
                    date = re.findall(
                        r"(?<!\d)(20\d\d)[-_.]?([01]\d)[-_.]?([0-3]\d)(?!\d)", relative
                    )
                    batch = snapshot(code + relative, self.depth)
                    item["run"] = "-".join(date[-1]) if date else batch or "默认批次"
                elif "/" not in relative:
                    item["run"] = read_log("logs/" + Path(relative).name, "", item["stamp"])["run"]
                logs.append(item)
        files = []
        for k, f in self.files.items():
            if not k.startswith("campaigns/" + c + "/") or not k.lower().endswith(".sas"):
                continue
            snap = snapshot(k, self.depth)
            files.append(
                dict(
                    path=k,
                    rev=f["rev"],
                    stage=f["stage"],
                    snapshot=snap,
                    obsolete=bool(
                        re.search(
                            r"(?i)xxx|(?:^|/)archive(?:[/_. -]|$)|(?:^|[/_. -])(?:obsolete|backup|废弃)(?:[/_. -]|$)",
                            k[len("campaigns/" + c + "/") :],
                        )
                    ),
                    group=clean_key(k),
                    stamp=f["stamp"],
                    modified=datetime.fromtimestamp(f["stamp"] / 1e9).isoformat(timespec="seconds"),
                    logs=[],
                )
            )
        # Treat sibling dates as competing snapshots only if programs repeat.
        groups = {}
        for f in files:
            snap = f["snapshot"]
            if snap:
                parent = snap.rpartition("/")[0]
                rel = f["path"][len(code) + len(snap) + 1 :]
                groups.setdefault((parent, rel.rpartition("/")[0], f["group"]), set()).add(snap)
        competing = {s for group in groups.values() if len(group) > 1 for s in group}
        if len({s.rpartition("/")[0] for s in competing}) > 1:
            competing.clear()  # Independent version families need folder review.
        for f in files:
            if f["snapshot"] not in competing:
                f["snapshot"] = ""
        by_stem = {}
        for f in files:
            by_stem.setdefault(Path(f["path"]).stem.lower(), []).append(f)

        def compact(value):
            return re.sub(r"[^a-z0-9]", "", value.casefold())

        for log in logs:
            raw = Path(log["path"]).stem.lower().removesuffix(".sas")
            candidates = by_stem.get(raw) or by_stem.get(log["stem"], [])
            if not candidates:
                continue
            dirs = [d.casefold() for d in log["relative"].split("/")[:-1]]

            def score(f, dirs=dirs):
                parts = f["path"][len(code) :].casefold().split("/")[:-1]
                exact = 0
                for a, b in zip(reversed(parts), reversed(dirs)):
                    if a != b:
                        break
                    exact += 1
                snap = compact(f["snapshot"].split("/")[-1])
                batch = bool(snap and any(compact(d).startswith(snap) for d in dirs))
                return (batch, exact, sum(1 for d in parts if d in dirs))

            best = max(map(score, candidates))
            winners = [f for f in candidates if score(f) == best]
            if len(winners) != 1:
                for f in winners:
                    f.setdefault("ambiguous", []).append(log["path"])
                continue
            group = winners[0]["logs"]
            duplicate = next(
                (
                    v
                    for v in group
                    if v["rev"] == log["rev"]
                    and v["run"] == log["run"]
                    and Path(v["path"]).name.casefold() == Path(log["path"]).name.casefold()
                    and v["path"].split("/")[0] != log["path"].split("/")[0]
                ),
                None,
            )
            if duplicate:
                duplicate["sources"].append(log["path"])
            else:
                group.append(log)
        # Separate same-named programs in independent subdirectories.
        for f in files:
            f["logs"].sort(key=lambda v: v["rank"], reverse=True)
            folder = f["path"][len("campaigns/" + c + "/") :].rpartition("/")[0]
            f["group"] = folder.replace(f["snapshot"], "", 1).strip("/") + "/" + f["group"]
        return sorted(files, key=lambda f: natural(f["path"])), logs

    def recommend(self, c, snap=None, run=None):
        files, _ = self.inventory(c)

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
            path = (
                f["path"][len("campaigns/" + c + "/") :].replace(f["snapshot"], "", 1).lstrip("/")
            )
            stages = ["环境", "数据准备", "基础客群", "清洗", "预统计", "质检", "渠道"]
            hint = r"(?i)^(?:\d+|[a-z][_. -])"
            ranked = path if re.match(hint, path) else path.split("/")[-1]
            return (
                (0, natural(ranked), natural(path))
                if re.match(hint, ranked)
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
