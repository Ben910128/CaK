"""Step 09. Freeze one project view, never publish or run SAS during export."""

import csv
import io
import json
import re
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from .baseline import verify
from .project import digest, encode, now
from .workbook import display, workbook

TITLES = {"campaign": "Campaign Migration Package", "attribute": "Attribute Knowledge Package"}


def confirmed(item):
    return bool((item.get("review") or {}).get("confirmed"))


def state(item):
    return "已确认" if confirmed(item) else "已存建议" if item.get("review") else "待审核"


def decision(item):
    return (item.get("review") or {}).get("edit", {})


def approved(b):
    return [
        i
        for i in b["instances"]
        if b["mode"] == "published"
        and i["ready"]
        and confirmed(i)
        and decision(i)["action"] in ("link", "new")
    ]


def summary(b, p):
    allrows = [m for d in b["campaigns"].values() for m in d["candidates"]]
    ready = approved(b)
    batch = digest([b["engine"], b["reference"], sorted((i["basis"], i["review"]) for i in ready)])[
        :24
    ]
    previous = p.get("delivery/" + batch) if ready else None
    return dict(
        kept=sum(m["keep"] for m in allrows),
        folded=sum(not m["keep"] for m in allrows),
        pending=[
            sum(not confirmed(r) for r in rows)
            for rows in (allrows, b["templates"], b["instances"])
        ],
        gaps=sum(d["gaps"] for d in b["campaigns"].values()),
        conflicts=sum(bool(h["risks"]) for i in b["instances"] for h in i["matches"]),
        linked=sum(decision(i)["action"] == "link" for i in ready),
        eligible=len(ready),
        submitted=previous and previous["time"],
        batch=batch,
        snapshot=digest(
            [
                b["engine"],
                b["reference"],
                b["mode"],
                [(c, d["revision"]) for c, d in b["campaigns"].items()],
                b["ticket"],
            ]
        ),
    )


def submit(agent, x, actor):
    from .knowledge import snapshot

    if x.get("mode") != "published":
        raise ValueError("只能提交已发布基线的人工确认项")
    board = snapshot(agent, x)
    info = board["delivery"]
    if not info["eligible"] or info["submitted"] or x.get("batch") != info["batch"]:
        raise ValueError("请检查提交版本、已确认项和重复提交")
    members = {m["id"]: m for d in board["campaigns"].values() for m in d["candidates"]}
    groups = {g["id"]: g for g in board["templates"]}
    items = []
    for i in approved(board):
        uses = [members[k] for k in i["members"]]
        items.append(
            dict(
                instance=i["id"],
                name=i["name"],
                entity=i["entity"],
                keys=i["keys"],
                formula=i["formula"],
                parameters=i["values"],
                sources=i["sources"],
                scope=groups[i["template"]]["logic"]["scope"],
                campaigns={
                    m["campaign"]: board["campaigns"][m["campaign"]]["version"] for m in uses
                },
                review=i["review"],
                **decision(i),
            )
        )
    stamp = dict(
        actor=actor, time=now(), batch=info["batch"], count=len(items), snapshot=info["snapshot"]
    )
    agent.p.put("delivery/" + info["batch"], dict(**stamp, items=items))
    agent.p.audit(actor, "submit", info["batch"], stamp)


def category(i, h):
    if (
        confirmed(i)
        and decision(i).get("action") == "reject"
        and h
        and decision(i)["code"] == h["code"]
    ):
        return "EXCLUDED"
    if not h:
        return "NEW_ATTRIBUTE"
    if h["risks"]:
        return "CONFLICT"
    reasons = " ".join(h["reasons"])
    if "实例标识一致" in reasons:
        return "EXACT_MATCH"
    if "计算表达式一致" in reasons:
        return "TEMPLATE_MATCH"
    if "物理来源" in reasons or "已审核映射" in reasons:
        return "SOURCE_MATCH"
    return "POSSIBLE_MATCH"


def csv_bytes(rows):
    fields = list(dict.fromkeys(k for row in rows for k in row)) or [
        "run_id",
        "old_table",
        "old_col",
        "new_table",
        "new_col",
        "mapping_type",
        "status",
        "review_decision",
        "review_note",
    ]

    def safe(v):
        v = display(v)
        return (
            "'" + v
            if v.lstrip().startswith(("=", "+", "-", "@")) or v.startswith(("\t", "\n", "\r"))
            else v
        )

    f = io.StringIO(newline="")
    writer = csv.writer(f)
    writer.writerow([safe(k) for k in fields])
    writer.writerows([safe(row.get(k)) for k in fields] for row in rows)
    return f.getvalue().encode("utf-8-sig")


def freeze(p, c, d, x):
    if "manifest" in x:
        root, manifest = verify(p, c, d["version"])

        def read(key):
            raw = (root / key).read_bytes()
            if digest(raw) != manifest["hashes"][key]:
                raise ValueError("基线已变动")
            return raw

        def load(key):
            return json.loads(read(key + ".json"))

        r = dict(
            **x["dag"],
            steps=x["steps"],
            standardized=read("analysis/campaign_standardized.sas"),
            inputs=load("campaign_io")["external"],
            issues=x["review"]["issues"],
            variables=load("session_context")["macro_variables"],
            profiles=load("analysis/metadata/macro_functions"),
            mapping=load("source_map"),
            comments=load("comments"),
            **load("resources"),
        )
        files = {k: read(k) for k in manifest["hashes"] if k.startswith("execution/")}
        return r, files, x["review"], x["schema"]
    r = x["result"]
    sel = x["draft"]
    files = {}
    driver = ["/* Static draft only. Run from execution/ after environment and source review. */"]
    for k in sorted(set(sel["order"]) | set(r["resources"])):
        data = (p.root / "source" / k).read_bytes()
        if digest(data) != p.files[k]["rev"]:
            raise ValueError("源文件已变化，请重新扫描")
        files["execution/source/" + k] = data
    for k in sel["order"]:
        if any(v in k for v in "'\r\n"):
            raise ValueError("SAS 入口路径含特殊字符")
        driver.append("%include 'source/" + k + "';")
    files["execution/main.sas"] = "\n".join(driver) + "\n"
    files["execution/environment.json"] = dict(
        original_paths=p.cfg["paths"],
        external_inputs=r["inputs"],
        notes="核实原路径、库、编码和运行参数。分析值未注入执行代码。",
    )
    tables = {v["table"] for s in r["steps"] for v in s["reads"] + s["writes"]}
    relevant = tables | {c + "/" + t for t in tables}
    schema = {
        key: {k: v for k, v in data.items() if k in relevant}
        for key, data in (("columns", p.meta), ("keys", p.keys))
    }
    return r, files, dict(inventory=x["files"], selection=sel, issues=r["issues"]), schema


def explorer(c, r, report):
    """Reuse the on-screen evidence graph without a server or external resources."""
    web = Path(__file__).resolve().parents[1] / "web"
    payload = encode(
        dict(
            campaign=c,
            steps=r["steps"],
            report=dict(attributes=report["attributes"]),
            dag=dict(nodes=r["nodes"], edges=r["edges"]),
        )
    ).replace("<", r"\u003c")
    return (
        """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'">
<title>CaK · 字段血缘与源码</title><style>"""
        + (web / "app.css").read_text(encoding="utf8")
        + """
main{margin:20px auto;padding:0 3%;max-width:1620px}.fg-grid{background:#fff}.fg-grid .fg-info,.fg-grid .fg-plot{max-height:max(380px,calc(100dvh - 212px))}</style>
<main><h1></h1>选择字段后，点击图中节点查看取值表达式、筛选条件与原始 SAS。静态分析，未运行 SAS。<div id="graph"></div></main>
<script type="application/json" id="data">"""
        + payload
        + """</script><script>"""
        + (web / "fields.js").read_text(encoding="utf8")
        + """
const data=JSON.parse(document.querySelector('#data').textContent)
document.querySelector('h1').textContent=data.campaign+' · 字段血缘'
const rows=data.report.attributes
const focus=new URLSearchParams(location.hash.slice(1)).get('field')
let idx=rows.findIndex(x=>x.version+'.'+x.field===focus)
if(idx<0)idx=rows.findIndex(x=>x.table==='WRK.CLEAN'&&x.field==='METRIC_WAN')
if(idx<0)idx=rows.findIndex(x=>x.table==='WRK.BASE'&&x.field==='METRIC_WAN')
drawFieldGraph(document.querySelector('#graph'),data.report,data.steps,Math.max(0,idx),null,false,data.dag)
</script></html>"""
    )


def add_campaign(out, c, d, x, frozen):
    r, files, review, schema = frozen
    report = x["report"]
    root = "Campaigns/" + c + "/"
    rules = []
    for m in d["candidates"]:
        for rule in m["rules"]:
            rules.append(
                dict(
                    **rule,
                    field=m["field"],
                    version=m["version"],
                    instance=m.get("instance"),
                    kept=m["keep"],
                )
            )
    data = dict(files)
    for name, value in dict(
        execution_dag=dict(nodes=r["nodes"], edges=r["edges"]),
        execution_tree=r["steps"],
        source_map=r["mapping"],
        macro_variables=r["variables"],
        resources=dict(includes=r["includes"], invocations=r["invocations"]),
        comments=r["comments"],
        schema=schema,
        table_lineage=report["tables"],
        field_lineage=dict(
            edges=report["fields"], attributes=report["attributes"], warnings=report["warnings"]
        ),
        campaign_rules=rules,
        review=review,
    ).items():
        data[name + ".json"] = value
    data["lineage.html"] = explorer(c, r, report)
    data["standardized.sas"] = r["standardized"]
    inventory = {f["path"]: f for f in review["inventory"]}
    data["execution_order.xlsx"] = workbook(
        "执行顺序",
        "顺序|阶段|脚本|输入表|输出表|建议依据|源版本",
        [
            [
                j,
                n["stage"],
                n["path"],
                n["inputs"],
                n["outputs"],
                inventory.get(n["path"], {}).get("reason", "见审核记录"),
                n["rev"][:12],
            ]
            for j, n in enumerate(r["nodes"], 1)
        ],
    )
    data["macro_variables.xlsx"] = workbook(
        "会话变量",
        "变量|分析值|来源|定义文件|行号|存在冲突|运行时|原始表达式",
        [
            [
                v.get(k)
                for k in (
                    "name",
                    "value",
                    "source",
                    "path",
                    "line",
                    "conflict",
                    "runtime",
                    "expression",
                )
            ]
            for v in r["variables"]
        ],
    )
    order = "\n".join(f"{j}. {n['stage']} · {n['path']}" for j, n in enumerate(r["nodes"], 1))
    issues = "\n".join(
        f"- {v.get('path', '')} L{v.get('line', '')} · {v['message']} {v.get('reason', '')}"
        for v in r["issues"]
    )
    data["campaign_profile.md"] = f"""# {c}

{d["version"]} · {review.get("actor", "未发布")} · 未运行 SAS

主表 {d["base"]}，保留 {sum(a["keep"] for a in d["candidates"])} 项属性使用记录，识别 {len(report["fields"])} 条字段依赖。
本次参考日志批次 {review["selection"].get("run") or "未指定"}。完整选码和版本证据见 review.json。

## 迁移核对

在同一 Session 按 execution/main.sas 的顺序处理，运行前须复核原始 LIBNAME、Include、外部表、文件写入位置与公共宏。
standardized.sas 用于分析，结合 source_map.json 回到原始位置。campaign_rules.json 按字段记录规则归属，可能重复。

## 执行顺序

{order}

## 待核对事项

{issues or "未发现静态分析提示，仍需在目标环境验证。"}
"""
    out.update({root + k: v for k, v in data.items()})
    return dict(
        title=c,
        sub=d["version"],
        meta=f"{len(r['nodes'])} 个脚本 · {len(report['fields'])} 条字段依赖 · {d['gaps']} 项提示",
        root=root,
        links=[
            "lineage.html",
            "campaign_profile.md",
            "execution_order.xlsx",
            "execution_dag.json",
            "macro_variables.xlsx",
            "standardized.sas",
            "source_map.json",
            "execution/main.sas",
            "field_lineage.json",
            "table_lineage.json",
            "campaign_rules.json",
            "review.json",
        ],
        sections=[("执行顺序", order), ("迁移核对", issues or "仍须验证 SAS 运行结果")],
    )


def partial_macro(m, steps, header, t):
    """Materialized-input kernels for DATA step updates, array N and PROC RANK."""
    field = m["field"]
    if not re.fullmatch(r"[A-Z_]\w{0,31}", field) or (
        t["parameters"] and "RANK (" not in t["logic"]["formula"]
    ):
        return None
    source = [steps[s]["resolved"] for s in m["steps"]]
    key = ", ".join(m["keys"])
    if not key or any(not re.fullmatch(r"[A-Z_]\w{0,31}", k) for k in m["keys"]):
        return None
    required = []
    body = []
    formula = t["logic"]["formula"]
    if formula.startswith("CONDITIONAL ("):
        for block in source:
            if not re.match(r"(?i)\s*data\s", block):
                continue
            for line in block.split(";"):
                match = re.fullmatch(
                    r"(?is)\s*if\s+((?:not\s+)?(?:prxmatch|missing|lengthn)\s*\(.*?)\s+then\s+"
                    + field
                    + r"\s*=\s*('[\w ]*'|[\d.]+)\s*",
                    line,
                )
                if not match:
                    continue
                cond = re.sub(r"'[^']*'", "", match[1])
                if not re.fullmatch(r"(?i)[\w\s(),.]+", cond):
                    return None
                required.extend(
                    x
                    for x in re.findall(r"[A-Z_]\w*", cond.upper())
                    if x
                    not in [
                        "PRXMATCH",
                        "MISSING",
                        "LENGTHN",
                        "STRIP",
                        "NOT",
                        "NE",
                        "EQ",
                        "GT",
                        "GE",
                        "LE",
                        "LT",
                    ]
                )
                body.append(" ".join(line.split()) + ";")
        if len(body) != formula.count("CONDITIONAL ("):
            return None
        required.append(field)
    elif formula.startswith("N ( OF "):
        for block in source:
            match = re.search(r"(?i)\barray\s+(\w+)\s*\[\d+\]\s+(\w+-\w+)\s*;", block)
            if match and re.search(
                r"(?i)\b" + field + r"\s*=\s*n\(\s*of\s+" + match[1] + r"\[\*\]\s*\)\s*;", block
            ):
                body = [match[0], field + " = n(of " + match[1] + "[*]);"]
                required = [match[2]]
    elif "RANK (" in formula:
        for block in source:
            match = re.fullmatch(
                r"(?is)\s*proc\s+rank\s+data=[\w.]+\s+out=[\w.]+\s+(groups=\d+\s+descending)\s*;\s*var\s+(\w+)\s*;\s*ranks\s+"
                + field
                + r"\s*;\s*run\s*;\s*",
                block,
            )
            if match:
                return (
                    "局部宏 · 排名步骤",
                    header
                    + f"""/* Input: complete ranking population with {key} and {match[2]}.
   Apply scope parameters to upstream scoring. Downstream missing-value substitution is separate. */
%macro {t["id"]}(cak_input=, cak_output=);
  proc rank data=&cak_input. out=&cak_output. {match[1]};
    var {match[2]};
    ranks {field};
  run;
%mend;
""",
                )
    if not body:
        return None
    return (
        "局部宏 · 需准备中间字段",
        header
        + f"""/* Materialize {key}, {", ".join(dict.fromkeys(required))} at the correct stages before use.
   Preserve original input values and aliases. This is only the update step. */
%macro {t["id"]}(cak_input=, cak_output=);
  data &cak_output.;
    set &cak_input.;
    """
        + "\n    ".join(body)
        + f"""
    keep {" ".join(m["keys"])} {field};
  run;
%mend;
""",
    )


def field_slice(edges, m):
    """Follow the value graph, keeping downstream consumers separate from the derivation."""
    root = m["version"] + "." + m["field"]
    indexed = {}
    for edge in edges:
        indexed.setdefault(edge["target"], []).append(edge)
    seen = set()
    pending = [root]
    up = []
    while pending:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        for edge in indexed.get(key, []):
            up.append(edge)
            dep = edge["source"]
            pending.append((dep["version"] or dep["table"] or "?") + "." + (dep["field"] or "?"))
    consumers = []
    reachable = {root}
    for edge in edges:
        dep = edge["source"]
        if (dep["version"] or dep["table"] or "?") + "." + (dep["field"] or "?") in reachable:
            consumers.append(edge)
            reachable.add(edge["target"])
    return list(reversed(up)), consumers


def template_sas(t, m, columns, steps):
    """Generate an uninvoked projection macro only for recognized single-source expressions."""
    logic = t["logic"]
    table = m["sources"][0].rsplit(".", 1)[0] if m["sources"] else ""
    names = columns.get(m["campaign"] + "/" + table, columns.get(table, []))
    keys = m["keys"]
    params = t["parameters"]

    def comment(v):
        return str(v).replace("*/", "* /")

    header = f"""/* {t["id"]} | {comment(t["name"])} | STATIC, UNTESTED
  Formula: {comment(logic["formula"])}
  Scope: {comment(" AND ".join(logic["scope"]) or "see original logic")}
  Attribute projection only. Verify grain, joins, deduplication and nulls.
  See Attributes/definitions/{m["instance"]}/original_logic.sas for the source.
*/
"""

    def manual(reason):
        return "人工复核 · " + reason, header + "/* MANUAL REVIEW: " + reason + " */\n" + "\n".join(
            "/* " + comment(k) + " -> " + comment(display(v)) + " */" for k, v in params.items()
        ) + "\n"

    partial = partial_macro(m, steps, header, t)
    if partial:
        return partial
    if not keys or not set(keys) <= set(names) or not re.fullmatch(r"\w+\.\w+", table):
        return manual("核实来源表和粒度键")
    if len({s.rsplit(".", 1)[0] for s in m["sources"]}) != 1:
        return manual("多表计算需核对连接")
    values = {}
    args = ["cak_input=" + table, "cak_output="]
    for k, s in params.items():
        name = s["name"]
        if name in ("CAK_INPUT", "CAK_OUTPUT") or s["type"] == "Set":
            return manual("集合或保留参数")
        if s["kind"] == "Fixed":
            v = str(s["values"][0])
            if not re.fullmatch(r"[-\w. ]+", v):
                return manual("固定参数需转义")
            v = "'" + v + "'" if s["type"] == "Text" else v
        else:
            args.append(name + "=")
            v = "&" + name + "."
            if s["type"] == "Text":
                v = '"' + v + '"'
        values[k] = v + ("d" if s["unit"] == "SAS Date" else "")
    allowed = set(
        [
            "SUM",
            "AVG",
            "COUNT",
            "MAX",
            "MIN",
            "MEAN",
            "DISTINCT",
            "INTCK",
            "LOWCASE",
            "STRIP",
            "COMPRESS",
            "NOT",
            "MISSING",
            "IN",
            "BETWEEN",
            "AND",
            "OR",
        ]
    ) | set(names)

    def convert(text):
        text = text.replace(table + ".", "")
        check = re.sub(r"'[\w ]*'|\$\w+", "", text)
        if (
            re.search(r"[^A-Z0-9_ \t(),.*+/<>=-]", check)
            or not set(re.findall(r"[A-Z_]\w*", check)) <= allowed
        ):
            raise ValueError()
        return re.sub(r"\$(\w+)", lambda m: values[m[1]], text)

    try:
        expr = convert(logic["formula"])
        scope = " and\n        ".join("(" + convert(v) + ")" for v in logic["scope"])
    except (ValueError, KeyError):
        return manual("条件分支、数组或特殊表达式")
    group = ", ".join(keys)
    aggregate = re.search(r"\b(SUM|COUNT|MIN|MAX|AVG|MEAN)\s*\(", expr)
    code = header + "%macro " + t["id"] + "(" + ", ".join(args) + ");\n"
    for a in args[1:]:
        code += (
            "  %if %length(%superq("
            + a[:-1]
            + "))=0 %then %do; %put ERROR: Missing "
            + a[:-1]
            + "; %return; %end;\n"
        )
    code += (
        "  proc sql;\n    create table &cak_output. as\n    select "
        + group
        + ",\n           "
        + expr
        + " as attribute_value\n    from &cak_input."
    )
    if scope:
        code += "\n    where " + scope
    if aggregate:
        code += "\n    group by " + group
    return "计算宏 · 待验证", code + ";\n  quit;\n%mend;\n"


def attribute_files(out, b, frozen):
    templates = {g["id"]: g for g in b["templates"]}
    members = {m["id"]: m for d in b["campaigns"].values() for m in d["candidates"]}
    instances = {i["id"]: i for i in b["instances"]}
    catalog = []
    usage = []
    groups = []
    pairs = []
    risks = []
    cards = []
    definitions = []
    status = {}
    for t in templates.values():
        m = members[t["members"][0]]
        label, code = template_sas(
            t,
            m,
            frozen[m["campaign"]][3].get("columns", {}),
            b["campaigns"][m["campaign"]]["steps"],
        )
        status[t["id"]] = label
        base = "Templates/" + t["id"] + "/"
        out[base + "template.sas"] = code
        out[base + "parameters.json"] = t["parameters"]
        out[base + "template.json"] = dict(**t, implementation=label)
        out[base + "instances.json"] = [instances[k] for k in t["instances"]]
        groups.append(
            [
                t["id"],
                t["name"],
                len(t["instances"]),
                len(t["campaigns"]),
                t["logic"]["formula"],
                list(t["parameters"]),
                label,
                state(t),
            ]
        )
    for i in instances.values():
        t = templates[i["template"]]
        used = [members[k] for k in i["members"]]
        lineage = []
        code = []
        policy = []
        locations = []
        runtime = []
        for m in used:
            c = m["campaign"]
            d = b["campaigns"][c]
            sids = list(dict.fromkeys(m["steps"] + [r["step"] for r in m["rules"]]))
            selected = [s for s in frozen[c][0]["steps"] if s["id"] in sids]
            edges, consumers = field_slice(frozen[c][0]["_edges"], m)
            lineage.append(
                dict(
                    campaign=c,
                    baseline=d["version"],
                    revision=d["revision"],
                    target=m["version"] + "." + m["field"],
                    steps=selected,
                    edges=edges,
                    consumers=consumers,
                    sources=m["sources"],
                    rules=m["rules"],
                    shape=m["shape"],
                )
            )
            usage.append(
                [
                    i["id"],
                    i["name"],
                    c,
                    d["version"],
                    m["version"],
                    m["field"],
                    m["shape"],
                    m["steps"],
                    m["path"],
                    m["line"],
                    state(m),
                ]
            )
            for s in selected:
                place = f"{c} · {s['id']} · {s['path']} L{s['line']}"
                locations.append(place)
                code.append(
                    "/* " + place.replace("*/", "* /") + " */\n" + s["original"].strip() + "\n"
                )
            for r in m["rules"]:
                if r["role"] in ("Eligibility", "Execution"):
                    s = d["steps"][r["step"]]
                    policy.append(
                        f"{c} · {r['step']} L{s['line']} · "
                        + ("客群" if r["role"] == "Eligibility" else "执行")
                        + f" · {r['op']} {r['text']}"
                    )
            for k, v in m["params"].items():
                if t["parameters"][k]["kind"] == "Runtime":
                    runtime.append(
                        c + " · " + t["parameters"][k]["name"] + " = " + display(v["value"])
                    )
        for h in i["matches"] or [None]:
            row = [
                i["id"],
                i["name"],
                category(i, h),
                (h or {}).get("code"),
                (h or {}).get("name"),
                (h or {}).get("score"),
                (h or {}).get("reasons"),
                (h or {}).get("risks"),
                state(i),
                decision(i).get("action"),
                decision(i).get("code"),
            ]
            pairs.append(row)
            if h and h["risks"]:
                risks.append(row)
        folder = "Attributes/definitions/" + i["id"] + "/"
        params = ", ".join(k + " = " + display(v) for k, v in i["values"].items()) or "无实例参数"
        campaigns = sorted({m["campaign"] for m in used})
        flag = status[t["id"]]
        record = dict(
            **i,
            uses=used,
            logic=t["logic"],
            implementation=flag,
            campaigns=campaigns,
            risks=t["risks"],
            match_state=state(i),
        )
        definitions.append(record)
        out[folder + "definition.json"] = record
        out[folder + "lineage.json"] = lineage
        out[folder + "original_logic.sas"] = (
            "/* Evidence excerpts only. Includes campaign rules. Not an execution driver. */\n\n"
            + "\n".join(code)
        )
        summary = business(i, t)
        sections = [
            ("业务口径 · 静态推断", summary),
            ("计算表达式", i["formula"]),
            ("属性范围", "\n".join(t["logic"]["scope"]) or "未识别单独范围"),
            ("实例参数", params),
            ("运行参数", "\n".join(runtime) or "无"),
            ("客群筛选与执行条件", "\n".join(policy) or "未识别"),
            ("来源与代码定位", "\n".join(locations)),
            (
                "下游字段",
                "\n".join(
                    u["campaign"] + " · " + e["target"] for u in lineage for e in u["consumers"]
                )
                or "未识别",
            ),
            ("复核提示", flag + "\n" + "\n".join(t["risks"])),
            (
                "目录候选 · " + state(i),
                "\n".join(
                    f"{h['code']} · {h['name']} · {category(i, h)} · {h['score']} 分 "
                    + display(h["risks"])
                    for h in i["matches"]
                )
                or "未命中，建议核实是否新建",
            ),
        ]
        out[folder + "business_definition.md"] = (
            "# "
            + i["name"]
            + " · "
            + i["id"]
            + "\n\n"
            + t["id"]
            + " · "
            + display(campaigns)
            + "\n\n"
            + "\n\n".join("## " + k + "\n\n" + v.replace("\n", "  \n") for k, v in sections)
            + "\n"
        )
        catalog.append(
            [
                i["id"],
                i["name"],
                i["entity"],
                i["keys"],
                i["kind"],
                params,
                campaigns,
                i["sources"],
                i["formula"],
                i["template"],
                state(i),
                flag,
            ]
        )
        cards.append(
            dict(
                title=i["name"],
                sub=display(campaigns),
                meta=i["id"] + " · " + t["id"] + " · " + state(i),
                root=folder,
                graphs=[
                    dict(
                        path="Attributes/graphs/" + m["campaign"] + "/lineage.html",
                        campaign=m["campaign"],
                        field=m["version"] + "." + m["field"],
                    )
                    for m in used
                ],
                links=[
                    "business_definition.md",
                    "definition.json",
                    "original_logic.sas",
                    "lineage.json",
                    "/Templates/" + t["id"] + "/template.sas",
                    "/Templates/" + t["id"] + "/instances.json",
                ],
                sections=sections + [("SAS 代码块", "\n".join(code))],
            )
        )
    out["Attributes/attribute_catalog.json"] = definitions
    out["Attributes/attribute_catalog.xlsx"] = workbook(
        "属性目录",
        "实例|名称|主体|粒度键|分类|参数|使用 Campaign|来源|公式|模板|匹配审核|实现状态",
        catalog,
    )
    out["Attributes/attribute_usage.xlsx"] = workbook(
        "属性使用", "实例|名称|Campaign|版本|表版本|字段|形态|步骤|文件|起始行|发现审核", usage
    )
    out["Templates/template_catalog.xlsx"] = workbook(
        "模板目录", "模板|名称|实例数|Campaign 数|计算表达式|参数|实现状态|审核", groups
    )
    headers = "实例|名称|候选类型|目录编码|目录名称|分数|依据|冲突原因|实例审核|处理方式|选择编码"
    out["Matching/attribute_matching.xlsx"] = workbook("匹配建议", headers, pairs)
    out["Matching/conflicts.xlsx"] = workbook("候选冲突", headers, risks)
    out["Matching/approved_mapping.json"] = [
        dict(instance=i["id"], template=i["template"], code=decision(i)["code"], review=i["review"])
        for i in approved(b)
        if decision(i)["action"] == "link"
    ]
    out["Matching/decisions.json"] = [
        dict(instance=i["id"], review=i["review"]) for i in instances.values() if i["review"]
    ]
    out["Matching/reference_catalog.json"] = b["catalog"]
    out["Attributes/folded_candidates.json"] = [
        {k: m[k] for k in ("campaign", "version", "field", "reasons", "review")}
        for m in members.values()
        if not m["keep"]
    ]
    return sorted(cards, key=lambda x: (x["title"] != "METRIC_WAN", x["sub"], x["title"]))


def business(i, t):
    formula = i["formula"]
    agg = re.fullmatch(r"(SUM|AVG|MAX|MIN|COUNT) \( (.+?) \)( / 10000)?", formula)
    what = formula
    if agg:
        op = {
            "SUM": "求和",
            "AVG": "求平均",
            "MAX": "取最大值",
            "MIN": "取最小值",
            "COUNT": "计数",
        }[agg[1]]
        what = "对 " + agg[2] + " " + op + ("，结果除以 10,000" if agg[3] else "")
    keys = display(i["keys"]) or "待核对"
    desc = f"{i['entity']} · 按 {keys} 统计，{what}。"
    scope = " ".join(t["logic"]["scope"])
    v = i["bindings"]
    if (
        "MATURITY_DT >= $AS_OF_DATE + 0" in scope
        and "MATURITY_DT <= $AS_OF_DATE + $WINDOW_DAYS" in scope
        and type(v.get("WINDOW_DAYS")) is int
    ):
        n = v["WINDOW_DAYS"]
        desc += f" 到期日从基准日到第 {n} 天，含首尾，共 {n + 1} 个自然日。"
    if "CURRENCY" in v:
        desc += " 币种 " + str(v["CURRENCY"]) + "。"
    return desc


def project_files(agent, b, frozen):
    info = b["delivery"]
    out = {}
    rows = []
    inventory = []
    macros = {}
    for c, d in b["campaigns"].items():
        r, _, audit, _ = frozen[c]
        rows.append(
            [
                c,
                d["version"],
                len(r["nodes"]),
                d["base"],
                sum(m["keep"] for m in d["candidates"]),
                len(r["_edges"]),
                len(r["inputs"]),
                d["gaps"],
                audit.get("actor", "未发布"),
            ]
        )
        for f in audit["inventory"]:
            order = audit["selection"]["order"]
            k = f["path"]
            inventory.append(
                [
                    c,
                    k,
                    order.index(k) + 1 if k in order else "",
                    f.get("stage"),
                    f.get("obsolete"),
                    f.get("modified"),
                    [log.get("status", "") for log in f.get("logs", [])],
                    f.get("rev"),
                ]
            )
        for m in r["profiles"]:
            macros[m["signature"]] = m
    out["Project/project_summary.xlsx"] = workbook(
        "项目总览",
        "Campaign|分析版本|脚本数|主表|属性使用数|字段依赖数|外部输入数|提示数|基线审核人",
        rows,
    )
    out["Project/campaign_inventory.xlsx"] = workbook(
        "选码清单", "Campaign|路径|入选顺序|阶段|废弃标记|修改时间|日志状态|版本摘要", inventory
    )
    out["Project/macro_catalog.xlsx"] = workbook(
        "公共宏",
        "名称|来源|行号|类型|输入|输出|动态代码|审核人|审核版本",
        [
            [
                m["name"],
                m["path"],
                m["line"],
                m["type"],
                m["inputs"],
                m["outputs"],
                m["dynamic"],
                (m["review"] or {}).get("actor", "待审核"),
                (m["review"] or {}).get("version"),
            ]
            for m in macros.values()
        ],
    )
    out["Project/review_history.json"] = [
        json.loads(row[0]) for row in agent.p.db.execute("select entry from history order by id")
    ]
    out["Project/review_status.json"] = dict(
        **info, reference=b["snapshots"], excluded=b["excluded"]
    )
    return out


def make_zip(out, manifest):
    binary = {}
    for k, v in out.items():
        if any(
            part in ("", ".", "..")
            or part.endswith((" ", "."))
            or re.search(r'[\\:*?"<>|\x00-\x1f]', part)
            or re.fullmatch(r"(?i)(con|prn|nul|aux|com\d|lpt\d)(\..*)?", part)
            for part in k.split("/")
        ):
            raise ValueError("交付路径无效 " + k)
        binary[k] = (
            v if isinstance(v, bytes) else (v if isinstance(v, str) else encode(v)).encode("utf8")
        )
    if len(set(k.casefold() for k in binary)) != len(binary):
        raise ValueError("同名交付文件")
    manifest = dict(**manifest, hashes={k: digest(v) for k, v in binary.items()})
    binary["manifest.json"] = encode(manifest).encode()
    buf = io.BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as z:
        for k, data in sorted(binary.items()):
            z.writestr(k, data)
    return buf.getvalue()


def generate(agent, x, kinds=("campaign", "attribute")):
    from .knowledge import snapshot

    details = {}
    b = snapshot(agent, x, details)
    return package_snapshot(agent, x, b, details, kinds)


def package_snapshot(agent, x, b, details, kinds=("campaign","attribute"), scoped=False):
    from .knowledge import library
    info = b["delivery"]
    if x.get("snapshot", info["snapshot"]) != info["snapshot"]:
        raise ValueError("交付版本已变化，请刷新审核结果")
    if not details:
        raise ValueError("所选范围没有可交付的 Campaign")
    p = agent.p
    frozen = {c: freeze(p, c, d, details[c]) for c, d in b["campaigns"].items()}
    for c, item in frozen.items():
        report = details[c]["report"]
        steps = {s["id"]: s for s in item[0]["steps"]}
        # Supplement older field graphs with evidence inferred in attribute discovery.
        # The released report on disk remains immutable.
        for m in b["campaigns"][c]["candidates"]:
            if m["hasDag"] or not m["keep"]:
                continue
            step = steps[m["step"]]
            label = "隐含表达式" if m["shape"] == "Implicit" else "属性发现推断"
            report["attributes"].append(
                dict(
                    table=m["table"],
                    version=m["version"],
                    field=m["field"],
                    expression=label + " · " + m["expression"],
                    depends=m["inferred_inputs"],
                    conditions=step.get("conditions", []),
                    step=m["step"],
                    node=step["node"],
                    path=m["path"],
                    line=m["line"],
                    inferred=True,
                )
            )
            for dep in m["inferred_inputs"]:
                report["fields"].append(
                    dict(
                        source=dep,
                        target=m["version"] + "." + m["field"],
                        step=m["step"],
                        inferred=True,
                    )
                )
        item[0]["_edges"] = report["fields"]
    project = project_files(agent, b, frozen)
    if scoped:
        # Never export unrelated campaign history with a single-campaign task.
        project["Project/review_history.json"] = [
            row for row in project["Project/review_history.json"]
            if row["subject"] in details or (
                row["action"] == "knowledge" and set(row["details"].get("campaigns", {})) == set(details)
            )
        ]
    result = {}
    manifest = dict(
        format="CaK-09.1",
        engine=b["engine"],
        project=p.cfg["project_id"],
        mode=b["mode"],
        created=now(),
        execution_verified=False,
        delivery=info,
        templates=len(b["templates"]),
        instances=len(b["instances"]),
        reference=b["reference"],
        campaigns={
            c: dict(version=d["version"], revision=d["revision"]) for c, d in b["campaigns"].items()
        },
        excluded=b["excluded"],
    )
    for kind in kinds:
        title = TITLES[kind]
        out = project.copy()
        if kind == "campaign":
            cards = [
                add_campaign(out, c, d, details[c], frozen[c]) for c, d in b["campaigns"].items()
            ]
        else:
            cards = attribute_files(out, b, frozen)
            for c, (r, _, _, _) in frozen.items():
                out["Attributes/graphs/" + c + "/lineage.html"] = explorer(
                    c, r, details[c]["report"]
                )
            lib, _ = library(p)
            if digest(lib) != b["reference"]:
                raise ValueError("参考快照已变化")
            out["Matching/schema_mapping.csv"] = csv_bytes(lib["mapping"])
        files = sorted(
            k
            for k in out
            if k.endswith((".csv", ".xlsx", "approved_mapping.json"))
            and not k.startswith("Campaigns/")
        )
        files += ["manifest.json", "Project/review_status.json", "Project/review_history.json"]
        page = (Path(__file__).resolve().parents[1] / "web" / "reader.html").read_text(
            encoding="utf8"
        )
        payload = (
            encode(dict(cards=cards, files=files, title=title, **manifest))
            .replace("<", r"\u003c")
            .replace(">", r"\u003e")
            .replace("&", r"\u0026")
        )
        out["index.html"] = page.replace("__TITLE__", title).replace("__DATA__", payload)
        out["README.md"] = f"""# {title}

{manifest["mode"]} · {manifest["created"]} · {info["snapshot"][:12]}

解压后打开 index.html。点击字段血缘可离线查看图形和对应源代码。项目总览和人工审核轨迹位于 Project。逐文件 SHA-256 见 manifest.json，未纳入的 Campaign 见 excluded。
本包为本地静态分析，未执行 SAS。draft 表示尚未发布，published 使用各 Campaign 已校验的最新基线，属性确认状态另列。
包内可能含未脱敏源码、宏值、业务条件和审核记录，请按内部资料管理。

迁移包中，入口在各 Campaign 的 execution/main.sas。运行前请审查环境、输入和写入路径。standardized.sas 仅作分析。
属性包中，definition.json 包含每次使用的参数和规则，original_logic.sas 是证据片段。template.sas 仅提取属性计算，不含客群和执行规则。
计算宏为单表计算，局部宏只覆盖特定步骤，需按注释准备中间输入。人工复核项只给出口径与证据，不生成可调用宏。调用时传入输出表 cak_output 以及 parameters.json 的非固定参数，日期用 DDMMMYYYY，文本不带引号。请先检查源表、键及实例口径。
匹配表每行表示一个候选对，分数和匹配类型仅作建议。EXACT_MATCH 表示实例标识相同，TEMPLATE_MATCH 表示表达式相同，SOURCE_MATCH 表示来源关联，POSSIBLE_MATCH 表示弱证据，CONFLICT 表示冲突，NEW_ATTRIBUTE 表示未命中，EXCLUDED 表示人工排除。只有正式确认关联才会进入 approved_mapping.json。
"""
        result[kind] = make_zip(out, dict(**manifest, package=title))
    return result
