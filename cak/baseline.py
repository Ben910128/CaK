"""Publish a reviewed selection to a new immutable directory, then read by digest."""

import json
import re
import tempfile
from pathlib import Path

from .lineage import lineage, trace
from .project import VERSION, digest, encode, now
from .sas import hidden


def validate(p, c, d):
    inv, logs = p.inventory(c)
    valid = {f["path"] for f in inv}
    if not isinstance(d, dict) or len(d["order"]) > 3000 or any(x not in valid for x in d["order"]):
        raise ValueError("所选文件不在当前 Campaign 中，请重新生成草稿")
    if d["run"] and d["run"] not in {x["run"] for x in logs}:
        raise ValueError("参考批次已变化")
    for k, v in d["manual"].items():
        if (
            not isinstance(v, str)
            or len(v) > 500
            or not v.strip()
            or re.search(r"[\n\r;%]|/\*|\*/", v)
        ):
            raise ValueError("宏值必须是单行数据，不能注入新的 SAS 语句")
    if any(not isinstance(reason, str) or not reason.strip() for reason in d["accepted"].values()):
        raise ValueError("接受缺口需要理由")
    if any(x.startswith("WORK.") for x in d["external"]):
        raise ValueError("WORK 表不能指定为上批输入")
    if not all(isinstance(x, str) for x in d["resources"].values()):
        raise ValueError("资源路径错误")


def package(p, c, d, a, actor, parent, history):
    invalid = [i for i in a["issues"] if i["block"] or not i["reason"]]
    if invalid:
        raise ValueError("存在未处理问题，请返回审核页")
    root = p.root / "output" / c
    if root.is_symlink():
        raise ValueError("输出目录异常")
    root.mkdir(parents=True, exist_ok=True)
    num = (
        max([int(x.name[1:]) for x in root.iterdir() if re.fullmatch("v[0-9]+", x.name)] + [0]) + 1
    )
    bid = f"v{num:04d}"
    manifest = dict(
        schema_version=VERSION,
        project_id=p.cfg["project_id"],
        campaign_id=c,
        baseline_id=bid,
        parent_id=parent,
        actor=actor,
        created=now(),
        scan=p.scanid,
        reference_run=d["run"],
        execution_verified=False,
        coverage="WITH_GAPS" if a["issues"] else "NO_KNOWN_GAPS",
        hashes={},
        source_revisions={},
    )
    with tempfile.TemporaryDirectory(dir=root, prefix=".build-") as tmp:
        base = Path(tmp) / "bundle"
        base.mkdir()

        def write(key, x):
            path = base / key
            path.parent.mkdir(parents=True, exist_ok=True)
            data = (
                x
                if isinstance(x, bytes)
                else (x if isinstance(x, str) else encode(x)).encode("utf8")
            )
            path.write_bytes(data)
            manifest["hashes"][key] = digest(data)

        files = set(d["order"]) | set(a["resources"])
        for key in sorted(files):
            data = (p.root / "source" / key).read_bytes()
            if digest(data) != p.files[key]["rev"]:
                raise ValueError("审批期间源文件发生变化")
            manifest["source_revisions"][key] = digest(data)
            write("execution/source/" + key, data)
            if key in d["order"]:
                write("clean/" + key, p.files[key]["text"])
        driver = [
            "/* Set the SAS working directory to execution/. Check external paths before submitting. */"
        ]
        for key in d["order"]:
            if "'" in key or "\n" in key:
                raise ValueError("入口文件路径含引号或换行")
            driver.append("%include 'source/" + key + "';")
        write("execution/main.sas", "\n".join(driver) + "\n")
        write(
            "execution/environment.json",
            dict(
                original_paths=p.cfg["paths"],
                external_inputs=a["inputs"],
                notes="请在源环境核实编码、原始 Include 路径、自动调用库、宏入口值及外部输入。手工分析值不会注入执行版。",
            ),
        )
        write("analysis/campaign_standardized.sas", a["standardized"])
        write("execution_order.json", a["nodes"])
        write("dag.json", dict(nodes=a["nodes"], edges=a["edges"]))
        write(
            "campaign_io.json",
            dict(
                external=a["inputs"],
                steps=[{k: s[k] for k in ["id", "node", "reads", "writes"]} for s in a["steps"]],
            ),
        )
        write(
            "session_context.json",
            dict(macro_variables=a["variables"], libraries=[x["lib"] for x in a["steps"]]),
        )
        write(
            "resources.json",
            dict(paths=a["resources"], includes=a["includes"], invocations=a["invocations"]),
        )
        write("source_map.json", a["mapping"])
        write("comments.json", a["comments"])
        for k, v in [
            ("macro_variables", "variables"),
            ("macro_references", "references"),
            ("macro_functions", "profiles"),
            ("macro_invocations", "invocations"),
            ("include_map", "includes"),
            ("unresolved_items", "issues"),
        ]:
            write("analysis/metadata/" + k + ".json", a[v])
        for m in a["profiles"]:
            write("analysis/macros/" + m["name"] + "_" + m["id"] + ".sas", m["source"])
        write(
            "review.json",
            dict(
                actor=actor,
                selection=d,
                issues=a["issues"],
                changes=history,
                inventory=[
                    {
                        **f,
                        "logs": [
                            {k: v for k, v in l.items() if k != "evidence"} for l in f["logs"]
                        ],
                    }
                    for f in p.inventory(c)[0]
                ],
            ),
        )
        report = lineage(a["steps"], p.meta, c)
        write("analysis/execution_tree.json", a["steps"])
        write("analysis/lineage.json", report)
        write("analysis/attributes.json", report["attributes"])
        # Keep only relevant schema rows in this Campaign's frozen snapshot.
        tables = {r["table"] for s in a["steps"] for r in s["reads"] + s["writes"]}
        relevant = tables | {c + "/" + t for t in tables}
        write("analysis/schema.json", dict(
            columns={k:v for k,v in p.meta.items() if k in relevant},
            keys={k:v for k,v in p.keys.items() if k in relevant}))
        write(
            "preparation_report.md",
            f"# {c} · {bid}\n\n审核人 {actor}。未运行 SAS。静态血缘仅供复核。\n\n"
            + "\n".join("- " + x for x in d["order"])
            + "\n\n## 已接受缺口和待验证逻辑\n\n"
            + "\n".join(
                "- " + msg
                for msg in [i["message"] + " · " + i["reason"] for i in a["issues"]]
                + report["warnings"]
            ),
        )
        (base / "manifest.json").write_text(encode(manifest), encoding="utf8")
        base.rename(root / bid)
    return manifest


def verify(p, c, bid):
    if not re.fullmatch(r"v[0-9]+", bid) or not p.get("published/" + c + "/" + bid):
        raise ValueError("未发布此版本")
    path = p.root / "output" / c / bid
    if (p.root / "output").resolve() not in path.resolve().parents:
        raise ValueError("路径无效")
    m = json.loads((path / "manifest.json").read_text(encoding="utf8"))
    if digest(m) != p.get("published/" + c + "/" + bid):
        raise ValueError("基线清单不一致")
    for k, v in m["hashes"].items():
        f = path / k
        if not f.is_file() or f.is_symlink() or digest(f.read_bytes()) != v:
            raise ValueError("内容校验失败 " + k)
    return path, m


def read(p, c, bid, table=None, field=None, step=None):
    path, m = verify(p, c, bid)

    def load(k):
        return json.loads((path / k).read_text(encoding="utf8"))

    report = load("analysis/lineage.json")
    steps = load("analysis/execution_tree.json")
    if table and field:
        return trace(report, steps, table, field, step)
    return dict(
        manifest=m,
        schema=load("analysis/schema.json") if "analysis/schema.json" in m["hashes"] else {},
        report=report,
        steps=steps,
        dag=load("dag.json"),
        review=load("review.json"),
        standardized=hidden(
            (path / "analysis/campaign_standardized.sas").read_text(encoding="utf8")
        ),
    )
