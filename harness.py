"""Checkpointed local CaK orchestration. No approval writes, shell, or SAS execution."""

import argparse
import io
import json
import os
import re
import sys
import tempfile
import uuid
from contextlib import contextmanager
from html import escape
from pathlib import Path
from urllib.parse import quote
from zipfile import ZipFile

from cak.agent import Agent
from cak.baseline import read, verify
from cak.knowledge import discover_rows, group_rows, library, match_rows
from cak.lineage import trace
from cak.project import SHARED, digest, encode, now

from cak.delivery import TITLES, freeze, package_snapshot

HOME = Path(__file__).resolve().parent
STORE = HOME / ".cak-tasks"
STEPS = (
    "project",
    "macro",
    "dag",
    "standard",
    "lineage",
    "attribute",
    "template",
    "matching",
    "delivery",
)
LABELS = (
    "项目扫描",
    "公共宏",
    "执行顺序与参数",
    "标准化 SAS",
    "字段血缘",
    "属性发现",
    "模板归纳",
    "目录匹配",
    "知识交付",
)
PORTS = {"advanced": 8772, "discovery_lab": 8773, "workspace": 8767}


def load(file):
    return json.loads(file.read_text(encoding="utf-8-sig"))


def write(file, data):
    file.parent.mkdir(parents=True, exist_ok=True)
    if not isinstance(data, bytes):
        data = (data if isinstance(data, str) else encode(data)).encode()
    with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as f:
        tmp = Path(f.name)
        f.write(data)
        f.flush()
        os.fsync(f.fileno())
    try:
        tmp.replace(file)
    finally:
        tmp.unlink(missing_ok=True)
    return digest(data)


@contextmanager
def exclusive(root):
    root.mkdir(exist_ok=True, parents=True)
    if root.is_symlink():
        raise ValueError("任务目录不能是链接")
    with (root / ".lock").open("a+b") as f:
        try:
            if os.name == "nt":
                import msvcrt

                f.seek(0)
                msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError("已有本机任务在运行，请稍后恢复") from exc
        yield


def safe(root, rel):
    path = root / rel
    if (
        Path(rel).is_absolute()
        or ".." in Path(rel).parts
        or root.resolve() not in path.resolve().parents
    ):
        raise ValueError("任务文件越界")
    return path


def engine():
    files = sorted((HOME / "cak").glob("*.py")) + [
        Path(__file__),
        HOME / "web" / "reader.html",
        HOME / "web" / "fields.js",
        HOME / "web" / "app.css",
    ]
    return digest([digest(f.read_bytes()) for f in files])


def versions(a, scope):
    result = {}
    for c in scope:
        vs = a.p.get("versions/" + c, [])
        if vs:
            m = verify(a.p, c, vs[-1]["id"])[1]
            result[c] = dict(id=m["baseline_id"], actor=m["actor"], scan=m["scan"], hash=digest(m))
    return result


def identity(a, state):
    scope = state["campaigns"]
    released = versions(a, scope)
    wait = {}
    for c in scope:
        if c not in released:
            wait[c] = "尚未确认执行基线"
        elif a.p.get("draft/" + c) is not None:
            wait[c] = "有更新的未发布草稿"
        elif released[c]["scan"] != a.p.scanid:
            wait[c] = "当前项目输入与发布版本不一致"
    mode = "draft" if wait else "published"
    macros = [(m["signature"], m["review"]) for m in a.reg.values() if m["path"].startswith(SHARED)]
    base = digest([engine(), a.p.scanid, scope])
    macro = digest([base, macros])
    execution = digest([macro, mode, released, [(c, a.p.get("draft/" + c)) for c in scope]])
    # Revision includes human knowledge decisions and reference imports.
    knowledge = digest([execution, a.revision, library(a.p)])
    return dict(
        mode=mode,
        wait=wait,
        released=released,
        inputs=[base, macro] + [execution] * 3 + [knowledge] * 4,
    )


def intact(root, entry):
    return all(
        safe(root, k).is_file() and digest(safe(root, k).read_bytes()) == v
        for k, v in entry["files"].items()
    )


def reusable(state, root, current):
    for i, entry in enumerate(state["done"]):
        if entry["input"] != current["inputs"][i] or not intact(root, entry):
            return i
    return len(state["done"])


def task_summary(root, state):
    review_files = [
        str(root / k)
        for stage in state["done"]
        if stage["stage"] == "dag"
        for k in stage["files"]
        if Path(k).name in ("review.json", "execution.json")
    ]
    return {
        k: state.get(k)
        for k in [
            "task",
            "workspace",
            "campaigns",
            "status",
            "mode",
            "updated",
            "review",
            "released",
            "next",
            "error",
            "outputs",
            "review_url",
        ]
    } | dict(
        completed=[e["stage"] for e in state["done"]],
        report=str(root / "index.html"),
        review_files=review_files,
        checkpoints=[e["summary"] for e in state["done"]],
        last_run=state.get("last_run"),
    )


def report(root, state):
    def link(path, name):
        return '<a href="' + quote(path) + '">' + escape(name) + "</a>"

    done = state["done"]
    phase = {
        "paused": "已暂停",
        "running": "运行中",
        "awaiting_review": "等待人工确认",
        "draft_ready": "草稿已生成 · 等待人工确认",
        "completed": "已按发布基线生成",
        "failed": "运行中断，待恢复",
    }.get(state["status"], state["status"])
    rows = []
    for i, name in enumerate(LABELS):
        e = done[i] if i < len(done) else None
        links = ""
        if e:
            links = "".join(
                link(path, Path(path).name)
                for path in e["files"]
                if path.endswith((".json", ".sas"))
                and not Path(path).name.startswith("_")
                and (i < 8)
            )
        rows.append(
            f"<tr><td>0{i + 1}　{name}</td>"
            f"<td>{escape(e['summary']) if e else '待执行'}</td><td>{links}</td></tr>"
        )
    links = "".join(
        link(item["page"], item["name"]) + link(item["zip"], "下载 ZIP")
        for item in state.get("outputs", [])
    )
    reasons = "".join("<li>" + escape(c + " · " + v) + "</li>" for c, v in state["review"].items())
    url = escape(state["review_url"], quote=True)
    version = "、".join(
        escape(c + " " + v["id"] + " · " + v["actor"]) for c, v in state["released"].items()
    )
    history = "".join(
        f"<li>{escape(run['time'])} · 复用 {len(run['reused'])} 步 · 本次执行 "
        f"{escape(' → '.join(LABELS[STEPS.index(k)] for k in run['executed']) or '无')} · "
        f"{escape(run['status'])}</li>"
        for run in state.get("runs", [])
    )
    write(
        root / "index.html",
        f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CaK · 任务进度</title><style>
body{{font:15px/1.65 'Segoe UI','Microsoft YaHei',sans-serif;
background:#f5f7fc;color:#222d4a;margin:4% auto;max-width:1080px;padding:0 20px}}
h1{{font-size:26px;margin:8px 0}}
small{{color:#596783}}
b{{color:#5145d6}}
a{{color:#4436ba;background:#eeecfc;text-decoration:none;
display:inline-block;border-radius:5px;padding:4px 9px;font-size:13px;margin:3px;
overflow-wrap:anywhere}}
table{{background:white;width:100%;border-collapse:collapse;margin:16px 0}}
td{{padding:13px;border-bottom:1px solid #e1e6f2}}
td:first-child{{min-width:9em;font-weight:600}}
td:last-child{{max-width:320px}}
code{{overflow-wrap:anywhere}}
</style>
<small>CaK · Code as Knowledge　/　Codex Harness　/　{state["task"]}</small>
<h1>{escape("、".join(state["campaigns"]))}</h1>
<b>{phase}　·　{len(done)} / 9</b>　{escape(state["updated"])}
<p>{version}</p><ul>{reasons}</ul><p>{escape(state.get("error", ""))}</p>{links}
<table>{"".join(rows)}</table><a href="{url}">打开审核工作台</a>
<p>回到 VS Code 的 Codex 对话输入 <code>$cak resume --task {state["task"]}</code></p>
<h3>断点记录</h3><ol>{history}</ol>
<small>本机静态分析，未执行 SAS。发布基线和属性决定分别审核。
草稿包含源码和分析值，仅供内部使用。</small></html>""",
    )


def checkpoint(root, s):
    s["updated"] = now()
    if s.get("runs"):
        s["last_run"]["status"] = s["status"]
        s["runs"][-1] = s["last_run"]
    write(root / "state.json", s)
    report(root, s)


def artifact(root, s, stage, key):
    entry = s["done"][STEPS.index(stage)]
    path = entry["dir"] + "/" + key
    if path not in entry["files"]:
        raise ValueError("任务缺少指定产物")
    return safe(root, path)


def cached(root, s, stage, key):
    return load(artifact(root, s, stage, key))


def execute(a, root, s, stage, folder):
    scope = s["campaigns"]
    mode = s["mode"]
    out = {}

    def put(k, v):
        target = safe(root, folder + "/" + k)
        out[folder + "/" + k] = write(target, v)

    def get(st, key):
        return cached(root, s, st, key)

    def work():
        return get("dag", "_analysis.json")

    if stage == "project":
        inv = a.list()
        selected = [
            {k: r[k] for k in ("name", "count", "logs")}
            for r in inv["campaigns"]
            if r["name"] in scope
        ]
        put(
            "inventory.json",
            dict(
                campaigns=selected,
                warnings=inv["warnings"],
                project_id=a.p.cfg["project_id"],
                scan=a.p.scanid,
            ),
        )
        summary = (
            f"{len(scope)} 个 Campaign · "
            f"{sum(i['count'] for i in selected)} 个 SAS 文件 · "
            f"{sum(i['logs'] for i in selected)} 份日志"
        )
    elif stage == "macro":
        public = [m for m in a.list()["macros"] if m["path"].startswith(SHARED)]
        put("macros.json", public)
        summary = f"{len(public)} 个公共宏 · {sum(not i['review'] for i in public)} 个尚未审核"
    elif stage == "dag":
        prepared = {}
        dags = {}
        todo = {}
        for c in scope:
            if mode == "published":
                x = read(a.p, c, s["released"][c]["id"])
                r = freeze(a.p, c, {"version": s["released"][c]["id"]}, x)[0]
                r["standardized"] = r["standardized"].decode()
                x["_frozen"] = r
                files = x["review"]["inventory"]
                sel = x["review"]["selection"]
            else:
                x = a.inspect(c)
                r = x["result"]
                files = x["files"]
                sel = x["draft"]
            prepared[c] = x
            dags[c] = dict(
                order=sel["order"],
                run=sel["run"],
                nodes=r["nodes"],
                edges=r["edges"],
                files=files,
                inputs=r["inputs"],
            )
            todo[c] = dict(
                issues=r["issues"],
                macros=[m["name"] for m in r["profiles"] if not m["review"]],
                unresolved=[v["name"] for v in r["variables"] if v["value"] is None],
                includes=r["includes"],
                note="草稿待复核" if mode == "draft" else "已发布，保留接受的缺口",
            )
        put("_analysis.json", prepared)
        put("execution.json", dags)
        put("review.json", todo)
        summary = (
            f"{sum(len(x['order']) for x in dags.values())} 个入选脚本 · "
            f"{sum(len(i['issues']) for i in todo.values())} 项分析提示"
        )
    elif stage == "standard":
        count = 0
        for c, x in work().items():
            r = x.get("result") or x["_frozen"]
            put(c + "/standardized.sas", r["standardized"])
            put(c + "/source_map.json", r["mapping"])
            count += len(r["standardized"].splitlines())
        summary = f"{count} 行分析代码 · 已保留源码定位"
    elif stage == "lineage":
        tables = fields = 0
        for c, x in work().items():
            r = x["report"]
            tables += len(r["tables"])
            fields += len(r["fields"])
            put(c + "/lineage.json", r)
        summary = f"{tables} 条表与步骤关系 · {fields} 条字段依赖"
    elif stage == "attribute":
        rows, _ = discover_rows(a, {"mode": mode}, prepared=work())
        put("attributes.json", rows)
        all_rows = [m for d in rows.values() for m in d["candidates"]]
        kept = sum(m["keep"] for m in all_rows)
        summary = f"{kept} 条保留候选 · {len(all_rows) - kept} 条折叠候选"
    elif stage == "template":
        rows = get("attribute", "attributes.json")
        groups, instances, _ = group_rows(a.p, rows)
        put("_grouped.json", rows)
        put("templates.json", groups)
        put("instances.json", instances)
        summary = f"{len(groups)} 个模板 · {len(instances)} 个实例"
    elif stage == "matching":
        rows = get("template", "_grouped.json")
        members = {m["id"]: m for d in rows.values() for m in d["candidates"] if m["keep"]}
        board = match_rows(
            a,
            mode,
            rows,
            {},
            get("template", "templates.json"),
            get("template", "instances.json"),
            members,
        )
        put("_board.json", board)
        put("matching.json", board["instances"])
        info = board["delivery"]
        put("review_status.json", dict(**info, reference=board["snapshots"]))
        summary = (
            f"{info['conflicts']} 对候选冲突 · "
            f"{info['linked']} 项确认关联 · "
            f"{info['pending'][-1]} 项匹配待审"
        )
    else:
        board = get("matching", "_board.json")
        archives = package_snapshot(a, {}, board, work(), scoped=not s["project"])
        outputs = []
        for kind, blob in archives.items():
            title = TITLES[kind]
            with ZipFile(io.BytesIO(blob)) as z:
                m = json.loads(z.read("manifest.json"))
                if (
                    set(m["campaigns"]) != set(scope)
                    or m["delivery"]["snapshot"] != board["delivery"]["snapshot"]
                    or m["mode"] != mode
                ):
                    raise ValueError("交付范围不一致")
                if set(z.namelist()) != set(m["hashes"]) | {"manifest.json"}:
                    raise ValueError("交付清单不完整")
                for path in z.namelist():
                    data = z.read(path)
                    if path != "manifest.json" and digest(data) != m["hashes"][path]:
                        raise ValueError("交付文件校验失败")
                    put(kind + "/" + path, data)
            put(title + ".zip", blob)
            outputs.append(
                dict(
                    name=title,
                    page=folder + "/" + kind + "/index.html",
                    zip=folder + "/" + title + ".zip",
                    sha256=digest(blob),
                )
            )
        s["outputs"] = outputs
        summary = "两个交付包已校验 · " + (
            "草稿" if mode == "draft" else "已发布执行基线，属性审核另列"
        )
    return dict(stage=stage, dir=folder, summary=summary, files=out, finished=now())


def task_workspace(state):
    """Follow an in-place folder rename only, never redirect unrelated workspaces."""
    old = Path(state["workspace"])
    previous = HOME.with_name("CoK")
    if old.parent == previous and not previous.exists():
        moved = HOME / old.name
        if (moved / "source/campaigns").is_dir():
            return moved
    return old


def resume(a, root, s, until=None, preview=False):
    current = identity(a, s)
    n = reusable(s, root, current)
    moved = Path(s["workspace"]) != a.p.root
    if moved or n < len(s["done"]):
        write(root / "history" / (uuid.uuid4().hex + ".json"), (root / "state.json").read_bytes())
    if moved:
        s["workspace"] = str(a.p.root)
        if "task=" not in s["review_url"]:
            separator = "&" if "?" in s["review_url"] else "?"
            s["review_url"] += separator + "task=" + s["task"]
    if n < len(s["done"]):
        s["done"] = s["done"][:n]
        s["outputs"] = []
    s.update(
        mode=current["mode"],
        released=current["released"],
        review=current["wait"],
        last_run=dict(time=now(), reused=list(STEPS[:n]), executed=[]),
        status="running",
        error="",
    )
    if s.get("runs") and s["runs"][-1].get("status") == "running":
        s["runs"][-1]["status"] = "interrupted"
    s.setdefault("runs", []).append(s["last_run"])
    limit = STEPS.index(until) + 1 if until else len(STEPS)
    if current["wait"] and not preview:
        limit = min(limit, 3)
    s["next"] = STEPS[n] if n < len(STEPS) else None
    checkpoint(root, s)
    try:
        for i in range(n, limit):
            stage = STEPS[i]
            folder = f"{i + 1:02}-{stage}-{uuid.uuid4().hex[:8]}"
            entry = execute(a, root, s, stage, folder)
            if a.p.get("revision", 0) != a.revision:
                raise ValueError("审核状态已变化，恢复时将重新核对")
            if i == len(STEPS) - 1:
                fresh = Agent(a.p.root)
                try:
                    if identity(fresh, s) != current:
                        raise ValueError("交付期间输入已变化，请恢复任务")
                finally:
                    fresh.close()
            s["done"].append(dict(**entry, input=current["inputs"][i]))
            s["last_run"]["executed"].append(stage)
            s["next"] = STEPS[i + 1] if i + 1 < len(STEPS) else None
            checkpoint(root, s)
        if len(s["done"]) == len(STEPS):
            s["status"] = "draft_ready" if current["wait"] else "completed"
        elif len(s["done"]) >= 3 and current["wait"] and not preview:
            s["status"] = "awaiting_review"
        else:
            s["status"] = "paused"
        if s["status"] in ("draft_ready", "awaiting_review"):
            s["next"] = "human_review"
    except (Exception, KeyboardInterrupt) as exc:
        s.update(status="failed", error=str(exc)[:280] or "中断", outputs=[])
        checkpoint(root, s)
        raise
    checkpoint(root, s)
    return task_summary(root, s)


def create(a, selected, task, port=None):
    project = selected is None
    scope = [selected] if selected else sorted(a.p.campaigns)
    if not scope or not set(scope) <= set(a.p.campaigns):
        raise ValueError("请核对工作区与 Campaign 名称")
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", task) or re.fullmatch(
        r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])", task
    ):
        raise ValueError("任务编号无效")
    root = STORE / task
    if port is not None and not 1 <= port <= 65535:
        raise ValueError("端口号无效")
    port = port or PORTS.get(a.p.root.name, 8767)
    url = f"http://127.0.0.1:{port}/"
    url += "?task=" + task
    if not project:
        url += "&review=" + quote(selected, safe="")
    s = dict(
        task=task,
        workspace=str(a.p.root),
        campaigns=scope,
        project=project,
        created=now(),
        status="new",
        mode="draft",
        done=[],
        outputs=[],
        review_url=url,
        review={},
        released={},
    )
    if root.exists():
        raise ValueError("任务编号已存在，请用 resume 继续原任务")
    root.mkdir()
    checkpoint(root, s)
    return root, s


def choose(task):
    if not task:
        items = sorted(STORE.glob("*/state.json"), key=lambda p: p.stat().st_mtime_ns)
        if not items:
            raise ValueError("尚无任务。请先 analyze")
        task = items[-1].parent.name
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,48}", task) or re.fullmatch(
        r"(?i:con|prn|aux|nul|com[1-9]|lpt[1-9])", task
    ):
        raise ValueError("任务编号无效")
    root = safe(STORE, task)
    s = load(safe(root, "state.json"))
    if s["task"] != task:
        raise ValueError("任务目录与状态不一致")
    return root, s


def value_trace(report, table, field):
    attrs = report["attributes"]
    target = next(
        (
            a
            for a in reversed(attrs)
            if a["field"] == field.upper() and table.upper() in (a["version"], a["table"])
        ),
        None,
    )
    if not target:
        raise ValueError("未找到目标字段")
    index = {(a["version"], a["field"]): a for a in attrs}
    sources = set()
    unknown = set()
    seen = set()
    chain = []

    def walk(row):
        k = (row["version"], row["field"])
        if k in seen:
            return
        seen.add(k)
        chain.append(
            {key: row[key] for key in ("step", "path", "line", "version", "field", "expression")}
        )
        for d in row["depends"]:
            dep = index.get((d["version"], d["field"]))
            if dep:
                walk(dep)
            elif d["version"] and not d["step"] and not d["table"].startswith("WORK."):
                sources.add(d["version"] + "." + d["field"])
            else:
                unknown.add(str(d["table"]) + "." + str(d["field"]))

    walk(target)
    return dict(
        target=target["version"] + "." + target["field"],
        value_steps=chain,
        sources=sorted(sources),
        unknown=sorted(unknown),
    )


def benchmark(c, x, truth):
    report = x["report"]
    if truth:
        gt = load(truth)
        if (
            gt.get("campaign") != c
            or gt.get("revision") != x.get("preview")
            or not x.get("preview")
        ):
            raise ValueError("标注版本与分析结果不同。请使用相同草稿版本")
        rows = []
        for identity_, item in gt["draft"]["sources"].items():
            if item.get("status") != "ok":
                continue
            sid, field_id = identity_.split("|", 1)
            table, field = field_id.rsplit(".", 1)
            v = value_trace(report, table, field)
            if v["value_steps"][0]["step"] != sid:
                raise ValueError("标注步骤不一致")
            expected = set(item["values"])
            actual = set(v["sources"])
            if not expected:
                raise ValueError("已核对的取值来源为空")
            rows.append(
                dict(
                    target=field_id,
                    correct=sorted(actual & expected),
                    missing=sorted(expected - actual),
                    extra=sorted(actual - expected),
                    unknown=v["unknown"],
                )
            )
        tp, fn, fp = [sum(len(r[k]) for r in rows) for k in ("correct", "missing", "extra")]
        return dict(
            kind="assisted_L1_only",
            gold=False,
            annotated=len(rows),
            results=rows,
            precision=tp / (tp + fp) if tp + fp else None,
            recall=tp / (tp + fn) if tp + fn else None,
            f1=2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
        )
    if c != "deposit/campaign1":
        return dict(kind="no_reference", gold=False, annotated=0)
    v = value_trace(report, "WRK.CLEAN", "METRIC_WAN")
    steps = v["value_steps"]
    by_step = {r["step"]: r for r in steps}
    checks = {
        "source": v["sources"] == ["ODS.TERM_CONTRACT@0.PRINCIPAL"] and not v["unknown"],
        "versions": [r["version"] for r in steps]
        == ["WRK.CLEAN@1", "WRK.BASE@2", "WRK.BASE@1", "WORK.JOINED@1", "WORK.MEASURE@1"],
        "sum": by_step.get("S19", {}).get("expression", "").lower() == "sum(principal)",
        "unit": by_step.get("S31", {}).get("expression", "").replace(" ", "").lower()
        == "metric/10000",
        "having": any(
            q["kind"] == "HAVING" and ">= 50000" in q["expression"]
            for r in report["attributes"]
            if r["step"] == "S19" and r["field"] == "METRIC"
            for q in r["conditions"]
        ),
    }
    return dict(
        kind="sample_regression_only",
        gold=False,
        checks=checks,
        passed=sum(checks.values()),
        total=len(checks),
    )


def run(args):
    with exclusive(STORE):
        if args.action == "list":
            return [
                dict(
                    task=t["task"],
                    status=t["status"],
                    workspace=str(task_workspace(t)),
                    campaigns=t["campaigns"],
                    updated=t["updated"],
                )
                for t in (
                    load(f)
                    for f in sorted(STORE.glob("*/state.json"), key=lambda p: -p.stat().st_mtime_ns)
                )
            ]
        if args.action == "analyze":
            workspace = Path(args.workspace or HOME / "workspace").resolve()
        else:
            root, s = choose(args.task)
            workspace = task_workspace(s)
            if args.workspace and Path(args.workspace).resolve() != workspace:
                raise ValueError("任务不属于指定工作区")
        if not (workspace / "source/campaigns").is_dir():
            raise ValueError("找不到工作区的 source/campaigns")
        a = Agent(workspace)
        try:
            if args.action == "analyze":
                root, s = create(a, args.campaign, args.task or uuid.uuid4().hex[:12], args.port)
            if args.action in ("analyze", "resume", "deliver"):
                return resume(a, root, s, args.until, args.preview)
            cur = identity(a, s)
            n = reusable(s, root, cur)
            if args.action == "status":
                status = task_summary(root, s)
                status["workspace"] = str(workspace)
                status.update(
                    reusable=STEPS[:n],
                    current_review=cur["wait"],
                    current_mode=cur["mode"],
                    stale=n < len(s["done"]),
                    current_released=cur["released"],
                )
                if status["stale"]:
                    status.update(next="resume", outputs=[], review_files=[])
                return status
            if n != len(s["done"]) or n < 3:
                raise ValueError("任务已变动或未完成 DAG，先执行 resume")
            c = args.campaign or (s["campaigns"][0] if len(s["campaigns"]) == 1 else None)
            if c not in s["campaigns"]:
                raise ValueError("请选择任务范围内的 Campaign")
            x = cached(root, s, "dag", "_analysis.json")[c]
            if args.action == "ground-truth":
                url = (
                    s["review_url"].split("?")[0] + "?gt=review"
                    if workspace == HOME / "advanced"
                    and c == "deposit/campaign1"
                    and s["mode"] == "draft"
                    else None
                )
                return dict(
                    campaign=c,
                    review_url=url,
                    version=x.get("preview") or x["manifest"]["baseline_id"],
                    mode=s["mode"],
                    target_rows=len(x["report"]["attributes"]),
                    manual_review_required=True,
                )
            if args.action == "benchmark":
                if not args.truth and workspace != HOME / "advanced":
                    raise ValueError("请提供同版本的 Ground Truth 草稿")
                result = benchmark(c, x, args.truth)
                file = root / (
                    "benchmark-" + digest([c, s["done"][2]["input"], result])[:12] + ".json"
                )
                write(
                    file,
                    dict(
                        campaign=c,
                        task=s["task"],
                        version=x.get("preview") or x["manifest"]["baseline_id"],
                        result=result,
                    ),
                )
                return dict(result=result, file=str(file))
            if not args.field or not args.table:
                raise ValueError("需指定 --table 和 --field")
            v = value_trace(x["report"], args.table, args.field)
            steps = (x.get("result") or x["_frozen"])["steps"]
            evidence = trace(x["report"], steps, args.table, args.field)
            file = root / ("trace-" + digest([c, s["done"][2]["input"], evidence])[:12] + ".json")
            write(
                file,
                dict(
                    campaign=c,
                    version=x.get("preview") or x["manifest"]["baseline_id"],
                    mode=s["mode"],
                    trace=v,
                    evidence=evidence,
                ),
            )
            return dict(**v, file=str(file), mode=s["mode"])
        finally:
            a.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "action",
        choices=[
            "analyze",
            "status",
            "resume",
            "deliver",
            "list",
            "trace",
            "benchmark",
            "ground-truth",
        ],
    )
    p.add_argument("campaign", nargs="?")
    p.add_argument("--workspace", type=Path)
    p.add_argument("--task")
    p.add_argument("--until", choices=STEPS)
    p.add_argument("--preview", action="store_true")
    p.add_argument("--port", type=int)
    p.add_argument("--truth", type=Path)
    p.add_argument("--table")
    p.add_argument("--field")
    args = p.parse_args()
    if args.campaign and args.action not in ("analyze", "trace", "ground-truth", "benchmark"):
        p.error("使用 --task 指定已有任务")
    if args.action == "deliver" and args.until:
        p.error("交付不支持 --until")
    if args.port is not None and args.action != "analyze":
        p.error("端口仅用于创建任务")
    try:
        print(encode(run(args)))
    except (ValueError, KeyError, OSError, TypeError) as exc:
        print(encode(dict(error=str(exc))), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
