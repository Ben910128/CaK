"""Commands shared by the local project workbench and the VS Code launcher."""

import stat
from argparse import Namespace

from . import intake as src
from . import metadata
from .agent import Agent


def project_action(root, meta, x):
    import harness as h

    if h.STORE != root / ".cak-tasks":
        raise ValueError("请使用项目入口 setup")
    action = x["action"]
    with h.exclusive(h.STORE):
        if action in ("mappings", "saveMappings", "previewMapping"):
            from .paths import edit

            return edit(root, x)
        cfg = src.load(root, "settings", src.DEFAULTS)
        bindings = src.load(root, "registry", {}).get("campaigns", {})
        if action == "env":
            return dict(settings=cfg, campaigns=bindings)
        if action == "configure":
            cfg = src.settings(x["settings"])
            src.save(root, "settings", cfg)
            return dict(settings=cfg, campaigns=bindings)
        if action in ("connection", "sync", "lookup"):
            if action != "connection" and not cfg.get("host"):
                raise ValueError("请先通过 setup 工作台配置 SFTP 和代码根目录")
            if action == "connection":
                form = x["settings"]
                roots = [
                    r
                    for r in form.get("roots", [])
                    if r.get("enabled", True)
                    and r.get("kind") != "logs"
                    and r.get("path", "").strip()
                ]
                cfg = src.settings(dict(form, roots=[], export=""))
            else:
                cfg = src.settings(cfg)
            if action != "connection":
                cid = src.identifier(x.get("id"))
                if (h.STORE / cid / "state.json").exists():
                    _, state = h.choose(cid)
                    if (
                        cid not in bindings
                        or state["campaigns"] != [bindings[cid]["campaign"]]
                        or state["workspace"] != str(root)
                        or state["project"]
                    ):
                        raise ValueError("已有同名任务，不能替换")
            with src.connect(cfg, x.get("password")) as client:
                if action == "connection":
                    skipped = []
                    for r in roots:
                        src.directories(
                            client, src.remote_path(r["path"].strip()), skipped
                        )
                    return dict(
                        ok=True, checked=len(roots) - len(skipped), skipped=skipped
                    )
                if action == "lookup":
                    skipped = []
                    return dict(
                        candidates=src.discover(client, cfg, cid, skipped),
                        id=cid,
                        skipped=skipped,
                    )
                result = src.synchronize(
                    root,
                    cfg,
                    client,
                    cid,
                    meta["depth"],
                    x.get("choice", ""),
                    x.get("force", False),
                )
                if "candidates" in result:
                    return result
            c = result["campaign"]
        elif action in ("prepare", "fetch", "import"):
            c = x.get("campaign")
            cid = next((key for key, v in bindings.items() if v["campaign"] == c), None)
            if not cid and c and c.upper() in bindings:
                cid = c.upper()
                c = bindings[cid]["campaign"]
            a = Agent(root)
            try:
                inspection = a.inspect(c)
                if x.get("ticket") and (
                    x["ticket"] != inspection["ticket"]
                    or x.get("preview") != inspection["preview"]
                ):
                    raise ValueError("请先保存当前草稿或重新扫描")
                if action == "prepare":
                    return metadata.request(
                        root,
                        c,
                        inspection,
                        cfg["export"],
                        x.get("force", False),
                        x.get("extra", ""),
                    )
                req = metadata.pending(root, c, inspection)
                if action == "fetch":
                    cfg = src.settings(cfg)
                    if req["path"] != cfg["export"] + "/cak_" + req["id"] + ".csv":
                        raise ValueError("输出路径已改变，请重新生成 SAS")
                    with src.connect(cfg, x.get("password")) as client:
                        try:
                            if not stat.S_ISREG(client.lstat(req["path"]).st_mode):
                                raise ValueError("采集结果必须是普通 CSV 文件")
                            with client.open(req["path"], "rb") as stream:
                                data = stream.read()
                        except PermissionError:
                            return dict(skipped=[req["path"]])
                else:
                    data = x["csv"].encode("utf8")
                result = metadata.ingest(root, req, data)
                if not cid:
                    return result
            finally:
                a.close()
        else:
            raise ValueError("未知的项目操作")
    exists = (h.STORE / cid / "state.json").is_file()
    args = Namespace(
        action="resume" if exists else "analyze",
        task=cid,
        campaign=c,
        port=meta["port"],
        workspace=root,
        until=None,
        preview=False,
    )
    result["task"] = h.run(args)
    return result
