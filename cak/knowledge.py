"""M3–M5 snapshots and explicitly versioned, local reviewer decisions."""

import json
import re
from pathlib import Path

from .baseline import read
from .discovery import KINDS, ROLE, discover
from .grain import ENTITIES
from .matching import FILES, conflicts, parse_csv, suggest
from .project import digest, now
from .templates import collect

ENGINE = "discovery-1.0"
HOME = Path(__file__).resolve().parents[1]


def library(p):
    tables = {}
    sources = {}
    for kind, name in FILES.items():
        item = p.get("reference/" + kind)
        if item:
            tables[kind] = item["rows"]
            sources[kind] = item["actor"] + " · " + item["time"]
        elif p.root in (HOME / "advanced", HOME / "discovery_lab"):
            tables[kind] = parse_csv(kind, (HOME / "samples" / name).read_text(encoding="utf8"))
            sources[kind] = "示例目录 · 模拟数据"
        else:
            tables[kind] = []
            sources[kind] = "尚未导入"
    return tables, sources


def decision_reader(p):
    decisions = {k: v for k, v in p.db.execute("select k,v from kv where k like 'knowledge/%'")}

    def lookup(stage, basis):
        row = decisions.get("knowledge/" + stage + "/" + basis)
        return json.loads(row) if row else None

    return lookup


def snapshot(agent, x, details=None):
    campaigns, excluded = discover_rows(agent, x, details)
    groups, instances, members = group_rows(agent.p, campaigns)
    return match_rows(agent, x.get("mode", "draft"), campaigns, excluded, groups, instances, members)


def discover_rows(agent, x, details=None, prepared=None):
    p = agent.p
    mode = x.get("mode", "draft")
    if mode not in ("draft", "published"):
        raise ValueError("请选择草稿或已发布基线")
    campaigns = {}
    excluded = {}
    lookup = decision_reader(p)
    names = sorted(
        set(p.campaigns)
        | {
            r[0].split("/", 1)[1]
            for r in p.db.execute("select k from kv where k like 'versions/%'")
        }
    )
    for c in (names if prepared is None else sorted(prepared)):
        if mode == "published":
            versions = p.get("versions/" + c, [])
            if not versions:
                excluded[c] = "尚未发布基线"
                continue
            version = versions[-1]["id"]
            base = read(p, c, version) if prepared is None else prepared[c]
            schema = base["schema"]
            data = discover(
                c, base["steps"], base["report"], schema.get("columns"), schema.get("keys")
            )
            ref = digest(base["manifest"])
            data["gaps"] = len(base["review"]["issues"])
            if not schema:
                data["schema_warning"] = "早期基线未冻结表结构，主体及透传字段需复核"
        else:
            if c not in p.campaigns:
                excluded[c] = "源码已不在扫描范围"
                continue
            work = prepared[c] if prepared is not None else agent.inspect(c, x.get("draft") if x.get("campaign") == c else None)
            res = work["result"]
            data = discover(c, res["steps"], work["report"], p.meta, p.keys)
            ref = digest([work["preview"], work["draft"], p.meta, p.keys])
            version = "草稿 " + work["preview"][:8]
            data["gaps"] = len(res["issues"])
        if details is not None:
            details[c] = base if mode == "published" else work
        data.update(version=version, revision=ref)
        campaigns[c] = data
        for a in data["candidates"]:
            a["basis"] = digest([ENGINE, mode, ref, a["id"]])
            review = lookup("M3", a["basis"])
            a["review"] = review
            if review:
                edit = review["edit"]
                a["changedGrain"] = edit["keys"] != a["keys"] or edit["entity"] != a["entity"]
                a.update({k: v for k, v in edit.items() if k != "roles"})
                for index, rule in enumerate(a["rules"]):
                    rule["role"] = edit["roles"][index]
    return campaigns, excluded


def group_rows(p, campaigns):
    groups, instances, members = collect(campaigns, decision_reader(p))
    for group in groups:
        if len(group["campaigns"]) > 1:
            for mid in group["members"]:
                members[mid]["score"] += 15
                members[mid]["reasons"].append(("跨 Campaign 复用候选", 15))
    for data in campaigns.values():
        data["candidates"].sort(
            key=lambda a: (not a["keep"], a["version"] != data["base"], -a["score"], a["field"])
        )
    return groups, instances, members


def match_rows(agent, mode, campaigns, excluded, groups, instances, members):
    p = agent.p
    lookup = decision_reader(p)
    lib, refs = library(p)
    sig = suggest(instances, members, groups, lib, lookup)
    groups.sort(key=lambda g: (-len(g["instances"]), -len(g["campaigns"]), g["name"]))
    instances.sort(key=lambda i: (not i["matches"], i["name"]))
    board = dict(
        engine=ENGINE,
        ticket=agent.ticket,
        mode=mode,
        campaigns=campaigns,
        excluded=excluded,
        templates=groups,
        instances=instances,
        reference=sig,
        snapshots=refs,
        catalog=lib["catalog"],
        mappingCount=len(lib["mapping"]),
        entities=ENTITIES,
        roles=ROLE,
        kinds=KINDS,
        execution_verified=False,
    )

    from .delivery import summary

    board["delivery"] = summary(board, p)
    return board


def text(value, limit=120):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"请填写 1 到 {limit} 字的有效内容")
    return value.strip()


def validate_edit(stage, item, edit, board, confirm):
    if confirm and (board["mode"] != "published" or not item.get("ready", True)):
        raise ValueError("确认需要已发布基线和已确认的上游决策")
    if stage == "M3":
        keys = edit["keys"]
        if (
            type(edit["keep"]) is not bool
            or edit["kind"] not in KINDS
            or edit["entity"] not in ENTITIES
            or not isinstance(keys, list)
            or not all(re.fullmatch(r"[\w.]+", k) for k in keys)
            or len(set(keys)) != len(keys)
        ):
            raise ValueError("主体、键或属性分类无效")
        if (
            confirm
            and edit["keep"]
            and (edit["entity"] == "Unknown" or not keys and edit["entity"] != "Population")
        ):
            raise ValueError("请核实主体和粒度，或折叠该属性")
        roles = edit["roles"]
        if (
            not isinstance(roles, list)
            or len(roles) != len(item["rules"])
            or any(r not in ROLE for r in roles)
        ):
            raise ValueError("请逐条核对规则分类")
        return dict(
            keep=edit["keep"],
            entity=edit["entity"],
            keys=keys,
            kind=edit["kind"],
            name=text(edit["name"]),
            split=text(edit["split"], 50) if edit.get("split") else "",
            roles=roles,
        )
    if stage == "M4":
        specs = edit["parameters"]
        if set(specs) != set(item["parameters"]):
            raise ValueError("参数清单发生变化")
        names = set()
        clean = {}
        for key, spec in specs.items():
            name = spec["name"].upper()
            kind = spec["kind"]
            if (
                not re.fullmatch(r"[A-Z_]\w{0,31}", name)
                or name in names
                or kind not in ("Runtime", "Attribute", "Fixed")
            ):
                raise ValueError("参数名应唯一且有效，请检查用途")
            if kind == "Fixed" and len(item["parameters"][key]["values"]) != 1:
                raise ValueError("同一固定规则存在多个值，请先在属性发现中按组拆分")
            if kind == "Runtime" and not key.startswith("AS_OF_DATE"):
                raise ValueError("窗口和业务范围不能降为运行日期")
            names.add(name)
            clean[key] = dict(name=name, kind=kind)
        return dict(name=text(edit["name"]), parameters=clean)
    if stage == "M5":
        action = edit["action"]
        if action not in ("link", "new", "defer", "reject"):
            raise ValueError("匹配操作无效")
        if confirm and action == "defer":
            raise ValueError("待核对项请保存为建议")
        code = ""
        if action in ("link", "reject"):
            entry = next((r for r in board["catalog"] if r["attr_code"] == edit["code"]), None)
            if not entry:
                raise ValueError("请选择目录内的属性")
            if action == "link" and confirm and conflicts(item, entry):
                raise ValueError("存在目录状态、粒度或口径冲突，请先核实再关联")
            code = entry["attr_code"]
        return dict(action=action, code=code)
    raise ValueError("未知审核阶段")


def record(agent, x, actor):
    p = agent.p
    if x["action"] == "reference":
        kind = x["kind"]
        rows = parse_csv(kind, x["csv"])
        old = p.get("reference/" + kind, {})
        change = dict(
            actor=actor,
            time=now(),
            count=len(rows),
            revision=digest(rows),
            version=old.get("version", 0) + 1,
        )
        p.put("reference/" + kind, dict(**change, rows=rows))
        p.audit(actor, "reference", FILES[kind], change)
        return
    board = snapshot(agent, x)
    stage = x["stage"]
    if stage == "M3":
        items = board["campaigns"][x.get("subject") or x["campaign"]]["candidates"]
    else:
        items = board["templates" if stage == "M4" else "instances"]
    item = next((a for a in items if a["basis"] == x["basis"]), None)
    if item is None:
        raise ValueError("该候选已变化，请重新核对")
    confirm = x["confirm"] is True
    edit = validate_edit(stage, item, x["edit"], board, confirm)
    info = dict(
        actor=actor,
        time=now(),
        confirmed=confirm,
        mode=board["mode"],
        basis=item["basis"],
        note=text(x["note"], 600),
        edit=edit,
        version=(item["review"] or {}).get("version", 0) + 1,
    )
    p.put("knowledge/" + stage + "/" + item["basis"], info)
    p.audit(
        actor,
        "knowledge",
        stage + " · " + item["id"],
        dict(
            **info,
            object=item.get("name"),
            campaigns={c: d["version"] for c, d in board["campaigns"].items()},
        ),
    )
