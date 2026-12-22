"""CaK project entry point. A process handles exactly one business workspace."""

import argparse
import hashlib
import os
import secrets
import socket
import sys
import uuid
from html import escape
from http.client import HTTPConnection, HTTPException
from pathlib import Path
from urllib.parse import quote

import harness as h
from cak.intake import identifier
from cak.diagnostics import request_log, summary
from cak.project import DEFAULT, encode
from cak.workflow import project_action

from cak.web import create as create_web

HOME = Path(__file__).resolve().parent
VERSION = h.load(HOME / "version.json")
MARKER = "project.json"
ACTIONS = (
    "analyze",
    "status",
    "resume",
    "deliver",
    "list",
    "trace",
    "benchmark",
    "ground-truth",
)


def project_root(explicit):
    root = (explicit or Path.cwd()).resolve()
    if explicit is None:
        for parent in (root, *root.parents):
            if (parent / MARKER).exists():
                return parent
    return root


def inside(root, rel):
    path = h.safe(root, rel)
    if path.resolve() != path:
        raise ValueError("项目管理路径不能是链接")
    return path


def check_layout(root):
    if (
        root == HOME
        or root == Path.home().resolve()
        or root == (Path.home() / ".cak").resolve()
        or HOME in root.parents
        or root == Path(root.anchor)
        or ((root / "harness.py").exists() and (root / "AGENTS.md").exists())
    ):
        raise ValueError("请选择工具安装目录以外的业务项目文件夹")
    for rel in (
        MARKER,
        "config.json",
        "source",
        "metadata",
        "knowledge",
        "output",
        "proposals",
        ".cak-tasks",
        ".cak",
        "delivery",
        "knowledge/code_knowledge.db",
    ):
        inside(root, rel)


def read_project(root):
    check_layout(root)
    marker = root / MARKER
    if not marker.is_file():
        raise ValueError(
            "请在业务项目根目录先运行 init，或用 --project 指定已初始化的项目"
        )
    meta = h.load(marker)
    if (
        not isinstance(meta, dict)
        or meta.get("product") != "CaK"
        or meta.get("format") != VERSION["project_format"]
        or not isinstance(meta.get("name"), str)
        or not isinstance(meta.get("id"), str)
        or not 1024 <= meta["port"] <= 65535
        or not (root / "config.json").is_file()
        or not (root / "source/campaigns").is_dir()
    ):
        raise ValueError("项目标识、配置或输入目录不完整，请核实项目")
    return meta


def pick_port(preferred):
    if preferred is not None and not 1024 <= preferred <= 65535:
        raise ValueError("本机服务端口范围为 1024 到 65535")
    if preferred:
        return preferred
    # Analysis can run without permission to bind sockets. Recheck the port on serve.
    try:
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            return sock.getsockname()[1]
    except PermissionError:
        return 10000 + secrets.randbelow(30000)


def initialize(root, args):
    check_layout(root)
    marker = root / MARKER
    if marker.exists():
        meta = read_project(root)
        if args.sample or args.depth or args.name or args.port:
            raise ValueError("项目已初始化，保留现有配置")
        return meta
    store = root / ".cak-tasks"
    if (store.exists() and any(store.iterdir())) or (
        root / "delivery" / "CaK.html"
    ).exists():
        raise ValueError("检测到已有任务或交付目录，请核对项目位置")
    if (
        args.sample
        and root.exists()
        and any(f.name not in (".vscode", ".git", ".DS_Store") for f in root.iterdir())
    ):
        raise ValueError("请为示例选择新的空目录")
    config = root / "config.json"
    if config.exists() and args.depth:
        raise ValueError("保留现有 config.json，请省略 --depth")
    if args.sample and args.depth:
        raise ValueError("示例使用既定的两级目录")
    port = pick_port(args.port)
    root.mkdir(parents=True, exist_ok=True)
    if args.sample:
        files = h.load(HOME / "advanced_files.json")
        for rel, info in files.items():
            src = inside(HOME / "advanced", rel)
            if h.digest(src.read_bytes()) != info["sha256"]:
                raise ValueError("示例与清单不一致")
        for rel, info in files.items():
            path = inside(root, rel)
            h.write(path, (HOME / "advanced" / rel).read_bytes())
            os.utime(path, (info["stamp"], info["stamp"]))
    if not config.exists():
        cfg = dict(
            DEFAULT, project_id=args.name or root.name, campaign_depth=args.depth or 1
        )
        cfg["paths"] = {**cfg["paths"], "/shared/common/": "common/"}
        h.write(config, cfg)
    for rel in (
        "source/common/macros",
        "source/common/libname",
        "delivery",
        ".cak-tasks",
    ):
        inside(root, rel).mkdir(parents=True, exist_ok=True)
    agent = h.Agent(root)
    try:
        meta = dict(
            product="CaK",
            format=VERSION["project_format"],
            id=uuid.uuid4().hex,
            name=args.name or root.name,
            port=port,
            sample=args.sample,
            created=h.now(),
            depth=agent.p.depth,
        )
        with marker.open("x", encoding="utf8") as out:
            out.write(encode(meta))
        return meta
    finally:
        agent.close()


def workspace_key(root, meta):
    return hashlib.sha256((str(root) + "|" + meta["id"]).encode()).hexdigest()


def web_server(root, meta):
    """Expose an opaque project ID for detecting a different process at a saved URL."""
    server = create_web(root, meta["port"])

    def operation(x):
        result = project_action(root, meta, x)
        if "task" in result:
            with h.exclusive(h.STORE):
                index(root, meta)
        return result

    server.operation = operation
    base = server.RequestHandlerClass

    class ProjectHandler(base):
        def do_GET(self):
            if self.path == "/cak-session" and self.allowed():
                return self.reply(
                    200,
                    workspace_key(root, meta) + " " + VERSION["version"],
                    "text/plain",
                )
            return super().do_GET()

        def reply(self, code, data, mime="application/json"):
            if code == 200 and mime == "text/html":
                # Only a boolean feature flag and an opaque project ID enter the page.
                data = data.replace(
                    "<html ",
                    f'<html data-cak="{workspace_key(root, meta)}" '
                    f'data-sample="{int(meta["sample"])}" ',
                    1,
                )
            return super().reply(code, data, mime)

    server.RequestHandlerClass = ProjectHandler
    return server


def serve(root, meta):
    url = f"http://127.0.0.1:{meta['port']}/"
    try:
        server = web_server(root, meta)
    except OSError as exc:
        conn = HTTPConnection("127.0.0.1", meta["port"], timeout=2)
        try:
            conn.request("GET", "/cak-session")
            session = (
                conn.getresponse().read(120).decode("ascii", errors="ignore").split()
            )
            if session and session[0] == workspace_key(root, meta):
                if session[1:] != [VERSION["version"]]:
                    raise ValueError(
                        "检测到同一项目的旧版工作台仍在运行，请在原 VS Code 终端停止它，再启动 CaK "
                        + VERSION["version"]
                    )
                return dict(url=url, active=True, version=VERSION["version"])
        except (OSError, ValueError, HTTPException):
            pass
        finally:
            conn.close()
        raise ValueError("端口不可用，请检查同端口服务，禁止在其他项目中审核") from exc
    with server:
        print(encode(dict(project=meta["name"], url=url)), flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            if server.agent:
                server.agent.close()


def index(root, meta):
    rows = []
    for path in sorted(
        h.STORE.glob("*/state.json"), key=lambda p: -p.stat().st_mtime_ns
    ):
        task, s = h.choose(path.parent.name)
        if Path(s["workspace"]) != root:
            raise ValueError("任务与当前项目目录不一致")
        url = quote("../.cak-tasks/" + task.name + "/index.html")
        rows.append(
            f'<tr><td><a href="{url}">{escape(task.name)}</a></td>'
            f"<td>{escape('、'.join(s['campaigns']))}</td><td>{escape(s['status'])}</td>"
            f"<td>{len(s['done'])}/9</td><td>{escape(s['updated'])}</td></tr>"
        )
    page = inside(root, "delivery/CaK.html")
    h.write(
        page,
        f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>CaK · 项目任务</title><style>body{{max-width:1100px;margin:6% auto;padding:20px;
font:16px/1.6 system-ui;color:#20294c;background:#f5f7fc}}table{{width:100%;background:white;
border-collapse:collapse}}td,th{{text-align:left;padding:14px;border-bottom:1px solid #dae0ec}}
a{{color:#4635be}}small{{color:#526485}}</style><small>CaK　/　项目任务与交付</small>
<h1>{escape(meta["name"])}</h1><p>选择任务查看九步记录、审核入口和交付包。使用前请核对最新状态。</p>
<table><tr><th>任务</th><th>Campaign</th><th>上次状态</th><th>进度</th><th>更新时间 UTC</th></tr>
{"".join(rows)}</table></html>""",
    )
    return str(page)


def execute(args):
    root = (
        (args.project or Path.cwd()).resolve()
        if args.action == "init"
        else project_root(args.project)
    )
    meta = initialize(root, args) if args.action == "init" else read_project(root)
    h.STORE = inside(root, ".cak-tasks")
    info = dict(
        project=meta["name"],
        workspace=str(root),
        version=VERSION["version"],
        port=meta["port"],
        project_id=meta["id"],
        skills=str(HOME / ".agents/skills"),
    )
    if args.action in ("setup", "serve"):
        return serve(root, meta)
    if args.action in ("init", "info"):
        with h.exclusive(h.STORE):
            return dict(info, delivery=index(root, meta), depth=meta["depth"])
    if args.action in ("campaign", "refresh", "lookup", "prepare", "fetch", "import"):
        x = dict(
            action={"campaign": "sync", "refresh": "sync"}.get(
                args.action, args.action
            ),
            campaign=args.campaign,
            id=args.campaign,
            choice=args.choice,
            force=args.force,
            extra=args.extra,
        )
        if x["action"] in ("sync", "lookup"):
            identifier(args.campaign)
        if x["action"] in ("sync", "lookup", "fetch"):
            if not sys.stdin.isatty():
                raise ValueError("请在本机 setup 工作台输入本次 SFTP 登录密码")
            from getpass import getpass

            x["password"] = getpass("SFTP password: ")
        if args.action == "import":
            if not args.csv or args.csv.suffix.lower() != ".csv":
                raise ValueError("请通过 --csv 指定本次采集的 CSV")
            x["csv"] = args.csv.read_text(encoding="utf-8-sig")
        with request_log(root, x, "cli") as event:
            result = project_action(root, meta, x)
            summary(event, result)
        if "task" in result:
            with h.exclusive(h.STORE):
                result["delivery"] = index(root, meta)
        return result
    if args.action == "resume" and args.campaign:
        if args.task:
            raise ValueError("请只指定一个任务")
        args.task = identifier(args.campaign)
        args.campaign = None
    args.workspace = root
    if args.action == "analyze":
        args.port = meta["port"]
    elif args.action != "list" and not args.task:
        choices = [f.parent.name for f in h.STORE.glob("*/state.json")]
        if len(choices) != 1:
            raise ValueError("请先 list，再用 --task 指定项目内的任务")
        args.task = choices[0]
    if args.action == "list":
        rows = h.run(args)
        if any(Path(row["workspace"]) != root for row in rows):
            raise ValueError("任务与当前项目目录不一致")
        return rows
    if (
        meta["sample"]
        and args.action in ("benchmark", "ground-truth")
        and not args.truth
    ):
        status = h.run(argparse.Namespace(**{**vars(args), "action": "status"}))
        if status["stale"] or "dag" not in status["completed"]:
            raise ValueError("请先恢复任务并完成 DAG")
        folder, state = h.choose(args.task)
        c = args.campaign or (
            state["campaigns"][0] if len(state["campaigns"]) == 1 else None
        )
        if c != "deposit/campaign1" or c not in state["campaigns"]:
            raise ValueError("内置示例仅支持 deposit/campaign1")
        x = h.cached(folder, state, "dag", "_analysis.json")[c]
        if args.action == "benchmark":
            return dict(campaign=c, task=args.task, result=h.benchmark(c, x, None))
        if state["mode"] != "draft":
            raise ValueError("当前标注原型仅支持草稿")
        return dict(
            campaign=c,
            task=args.task,
            version=x["preview"],
            manual_review_required=True,
            review_url=f"http://127.0.0.1:{meta['port']}/?gt=review",
        )
    result = h.run(args)
    if args.action in ("analyze", "resume", "deliver"):
        with h.exclusive(h.STORE):
            result["delivery"] = index(root, meta)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "action",
        choices=(
            "init",
            "info",
            "serve",
            "setup",
            "campaign",
            "refresh",
            "lookup",
            "prepare",
            "fetch",
            "import",
            *ACTIONS,
        ),
    )
    parser.add_argument("campaign", nargs="?")
    parser.add_argument("--project", type=Path)
    parser.add_argument("--task")
    parser.add_argument("--until", choices=h.STEPS)
    parser.add_argument("--preview", action="store_true")
    parser.add_argument("--sample", action="store_true")
    parser.add_argument("--depth", type=int, choices=range(1, 11))
    parser.add_argument("--port", type=int)
    parser.add_argument("--name")
    parser.add_argument("--truth", type=Path)
    parser.add_argument("--table")
    parser.add_argument("--field")
    parser.add_argument("--force", action="store_true")
    parser.add_argument("--choice")
    parser.add_argument("--extra", default="")
    parser.add_argument("--csv", type=Path)
    args = parser.parse_args()
    if (
        args.action in ("campaign", "refresh", "lookup", "prepare", "fetch", "import")
        and not args.campaign
    ):
        parser.error("请提供 Campaign ID")
    if args.action != "init" and any(
        [args.sample, args.depth, args.name, args.port is not None]
    ):
        parser.error("示例、层级、名称与端口只适用于 init")
    if args.campaign and args.action not in (
        "analyze",
        "trace",
        "benchmark",
        "ground-truth",
        "campaign",
        "refresh",
        "lookup",
        "prepare",
        "fetch",
        "import",
        "resume",
    ):
        parser.error("请用 --task 指定任务")
    if args.action == "deliver" and args.until:
        parser.error("交付不支持 --until")
    try:
        result = execute(args)
        if result is not None:
            print(encode(result))
    except (OSError, ValueError, KeyError, TypeError) as exc:
        print(encode(dict(error=str(exc))), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
