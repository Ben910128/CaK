"""Trace simple SQL projections and DATA steps. Preserve ambiguous or unsupported edges."""

import re

from .metadata import logical
from .analyze import norm, unique
from .sas import mask, split_args

STOP = set(
    "SELECT DISTINCT CASE WHEN THEN ELSE END AS OR AND NOT IS IN MISSING NULL BETWEEN LIKE CONTAINS FORMAT LENGTH LABEL ASC DESC HAVING WHERE GROUP ORDER BY ON JOIN FROM LEFT RIGHT OUTER INNER FULL EQ NE LT GT GE LE DO IF CALCULATED TRUE FALSE QUIT RUN".split()
)


def lineage(steps, metadata, c):
    schemas = {}
    links = []
    attrs = []
    warnings = []
    tables = []
    for st in steps:
        s = st["resolved"]
        code = mask(s)[0]
        reads = st["reads"]
        aliases = {}
        columns = {}
        for r in reads:
            t = r["table"]
            aliases[t] = r
            aliases[t.split(".")[-1]] = r
            columns[t] = schemas.get(
                (r["producer"], t), metadata.get(c + "/" + t, metadata.get(t, metadata.get(logical(t), [])))
            )
            tables.append(dict(source=r["id"], producer=r["producer"], target=st["id"]))
        for a in re.finditer(r"(?i)\b(?:from|join)\s+([\w.]+)\s+(?:as\s+)?(\w+)", code):
            table = norm(a[1])
            key = a[2].upper()
            if table in aliases and key not in STOP:
                aliases[key] = aliases[table]

        projections = {}

        def dependencies(expr):
            result = []
            for hit in re.finditer(
                r"(?i)(?<![\w&])(?:([a-z_]\w*)\.)?([a-z_]\w*)\b(?!\s*\()", mask(expr)[0]
            ):
                k = hit[2].upper()
                if (
                    not hit[1]
                    and k in {"D", "DT", "T"}
                    and hit.start()
                    and expr[hit.start() - 1] in "'\""
                ):
                    continue
                if not hit[1] and re.search(r"(?i)\bcalculated\s+$", expr[: hit.start()]):
                    if k not in projections:
                        warnings.append(st["id"] + " · 未定位计算列 " + k)
                    else:
                        for dep in projections[k][1]:
                            if dep not in result:
                                result.append(dep)
                    continue
                if k in STOP and not hit[1]:
                    continue
                if hit[1]:
                    opts = [aliases[hit[1].upper()]] if hit[1].upper() in aliases else []
                elif len(reads) == 1:
                    opts = reads
                else:
                    opts = [r for r in reads if k in columns[r["table"]] or not columns[r["table"]]]
                src = opts[0] if len(opts) == 1 else {}
                dep = dict(
                    table=src.get("table"), version=src.get("id"), step=src.get("producer"), field=k
                )
                if dep not in result:
                    result.append(dep)
                if not src:
                    warnings.append(st["id"] + " · 来源待判定 " + hit[0])
            return result

        conditions = []
        for m in re.finditer(
            r"(?is)\b(where|on|having|if)\s+(.+?)(?=;|\b(?:left |right |inner |full )?join\b|\b(?:where|group by|having|order by|then)\b|$)",
            code,
        ):
            expr = s[m.start(2) : m.end(2)].strip()
            conditions.append(dict(kind=m[1].upper(), expression=expr))
        group = re.search(r"(?is)\bgroup\s+by\s+(.+?)(?=\bhaving\b|\border\s+by\b|;|$)", code)
        if group:
            conditions.append(
                dict(kind="GROUP BY", expression=s[group.start(1) : group.end(1)].strip())
            )

        def star(alias=None):
            opts = [aliases[alias]] if alias in aliases else reads
            for r in opts:
                cols = columns[r["table"]]
                if not cols:
                    warnings.append(st["id"] + " · 缺少结构 " + r["table"])
                for col in cols or ["*"]:
                    projections[col] = (
                        col,
                        [dict(table=r["table"], version=r["id"], step=r["producer"], field=col)],
                    )

        q = re.search(r"(?is)\bselect\s+(?:distinct\s+)?(.*?)\bfrom\b", code)
        if q:
            for part in split_args(s[q.start(1) : q.end(1)]):
                x = re.fullmatch(r"(?i)(?:(\w+)\.)?\*", part.strip())
                if x:
                    star((x[1] or "").upper())
                    continue
                m = re.search(r"(?i)\bas\s+(\w+)\b", mask(part)[0])
                if m:
                    field = m[1].upper()
                    expr = part[: m.start()].strip()
                elif re.fullmatch(r"[\w.]+", part):
                    field = part.split(".")[-1].upper()
                    expr = part
                else:
                    warnings.append(st["id"] + " · 投影待判定 " + part[:80])
                    continue
                projections[field] = expr, dependencies(expr)
        else:
            star()
            data_step = code if re.match(r"(?i)\s*data\b", code) else ""
            for a in re.finditer(r"(?i)(?:^|;)\s*(\w+)\s*=\s*([^;]+)", data_step):
                expr = s[a.start(2) : a.end(2)].strip()
                field = a[1].upper()
                if field == "N":
                    literal = re.search(r"""(['"])([^'"]+)\1$""", s[a.start():a.start(1)])
                    if literal:
                        field = literal[2].upper()
                projections[field] = expr, dependencies(expr)
            for x in re.finditer(r"(?i)\b(keep|drop)\s+([\w\s]+);", data_step):
                subset = x[2].upper().split()
                projections = {
                    k: v
                    for k, v in projections.items()
                    if (k in subset) == (x[1].upper() == "KEEP")
                }
        if re.search(r"(?i)\b(?:array|retain|lag|hash|hiter)\b|\bthen\s+\w+\s*=", code):
            warnings.append(st["id"] + " · 条件赋值、查找或跨行状态需核实")
        if re.search(r"(?i)\bproc\s+(?:rank|summary|univariate|transpose|means|surveyselect)\b", code):
            warnings.append(st["id"] + " · 过程输出字段需核实")
        if re.search(r"(?i)\brename\s*=|\bunion\b|\bmerge\b|(?:set|from)\s+\(", code):
            warnings.append(st["id"] + " · 复杂投影需核实")
        for condition in conditions:
            condition["depends"] = dependencies(condition["expression"])
        st["conditions"] = conditions
        for w in st["writes"]:
            tables.append(dict(source=st["id"], target=w["id"]))
            if w["action"] == "delete":
                continue
            output = projections
            if w["table"].startswith("FILE:") and re.search(r"(?i)\bfile\s+", code):
                puts = re.findall(r"(?i)\bput\s+([^;]+);", code)
                if puts and all(re.fullmatch(r"[\w\s]+", expr) for expr in puts):
                    fields = unique(" ".join(puts).upper().split())
                    output = {k: projections.get(k, (k, dependencies(k))) for k in fields}
                else:
                    output = {}
                    warnings.append(st["id"] + " · 需人工核实 PUT 输出列")
            schemas[(st["id"], w["table"])] = list(output)
            for k, (expr, deps) in output.items():
                attr = dict(
                    table=w["table"],
                    version=w["id"],
                    field=k,
                    expression=expr,
                    depends=deps,
                    conditions=conditions,
                    step=st["id"],
                    node=st["node"],
                    path=st["path"],
                    line=st["line"],
                )
                attrs.append(attr)
                for dep in deps:
                    links.append(dict(source=dep, target=w["id"] + "." + k, step=st["id"]))
    return dict(tables=tables, fields=links, attributes=attrs, warnings=unique(warnings))


def trace(report, steps, table, field, step=None):
    attrs = report["attributes"]
    match = next(
        (
            a
            for a in reversed(attrs)
            if (not step or a["step"] == step)
            and table.upper() in [a["table"].upper(), a["version"].upper()]
            and field.upper() == a["field"]
        ),
        None,
    )
    if not match:
        raise ValueError("当前基线未识别该字段，请核对表结构或查看未解析项")
    seen = set()
    out = []

    def visit(a):
        k = (a["step"], a["version"], a["field"])
        if k in seen:
            return
        seen.add(k)
        st = next(s for s in steps if s["id"] == a["step"])
        out.append(dict(**a, original=st["original"], resolved=st["resolved"], chain=st["chain"]))
        for dep in a["depends"] + [d for c in a["conditions"] for d in c["depends"]]:
            if dep["step"]:
                for b in attrs:
                    if (
                        dep["step"] == b["step"]
                        and dep["field"] == b["field"]
                        and dep["table"] == b["table"]
                    ):
                        visit(b)

    visit(match)
    return out
