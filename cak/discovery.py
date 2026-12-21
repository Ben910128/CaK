"""Project a reviewable M3 slice without changing the frozen M2 graph."""

import re
from collections import defaultdict

from .grain import KEYS, infer, keylist, source_profile
from .lineage import STOP, lineage
from .project import digest
from .sas import mask

REF = re.compile(r"(?i)(?<![\w&])(?:([a-z_]\w*)\.)?([a-z_]\w*)\b(?!\s*\()")
AGG = r"(?:SUM|COUNT|AVG|MEAN|MIN|MAX|STD)"
KEY_NAMES = {k for names in KEYS.values() for k in names}
TECH = re.compile(r"^(?:_N_|_TYPE_|_FREQ_|_ERROR_|RC|ROW_NO|TEMP\d*|TMP\d*|RANDOM_NUM)$")
EXEC = re.compile(
    r"^(?:PRIORITY|HOLDOUT|OFFER_ID|ROUTE|REJECT_REASON|CONTROL|CHANNEL|BATCH_ID|SEND_KEY)$"
)
KINDS = ("Source", "Derived", "Flag", "Identifier", "Campaign", "Technical")
ROLE = ("Calculation", "Scope", "Eligibility", "Execution")


def simple(expr):
    return bool(re.fullmatch(r"(?:\w+\.)?\w+", expr.strip()))


def inline(code):
    return re.sub(r"\s+", " ", code.strip())


def parts(text):
    """Conjuncts only. Keep OR, BETWEEN, quoted strings and function arguments intact."""
    code = mask(text)[0]
    start = depth = 0
    between = False
    chunks = []
    for m in re.finditer(r"(?i)\(|\)|\b(?:AND|BETWEEN|OR)\b", code):
        op = m[0].upper()
        if op == "(":
            depth += 1
        elif op == ")":
            depth -= 1
        elif depth:
            continue
        elif op == "OR":
            return [text.strip()]
        elif op == "BETWEEN":
            between = True
        elif between:
            between = False
        else:
            chunks.append(text[start : m.start()].strip())
            start = m.end()
    return chunks + [text[start:].strip()]


def extras(st):
    """Capture temporary assignments even when KEEP removes them before M2 output."""
    sql = st["resolved"]
    code = mask(sql)[0]
    found = {}
    if re.match(r"(?i)\s*data\b", code):
        for x in re.finditer(r"(?i)(?:^|;)\s*(\w+)\s*=\s*([^;]+)", code):
            found[x[1].upper()] = sql[x.start(2) : x.end(2)].strip()
        for x in re.finditer(r"(?i);\s*(\w+)\s*\+\s*(\w+)\s*(?=;)", code):
            found[x[1].upper()] = "RUNNING_SUM(" + x[2] + ")"
        for x in re.finditer(r"(?i)\bTHEN\s+(\w+)\s*=\s*([^;]+)", code):
            field = x[1].upper()
            if field not in found:
                found[field] = "CONDITIONAL(" + field + ")"
    if re.search(r"(?i)\bproc\s+rank\b", code):
        vs = re.search(r"(?i);\s*var\s+([^;]+)", code)
        rs = re.search(r"(?i);\s*ranks\s+([^;]+)", code)
        if rs and vs:
            for v, r in zip(vs[1].split(), rs[1].split()):  # noqa: B905 - Python 3.9
                found[r.upper()] = "RANK(" + v + ")"
    if re.search(r"(?i)\bproc\s+(summary|means)\b", code):
        vs = re.search(r"(?i);\s*var\s+([^;]+)", code)
        for m in re.finditer(
            r"(?i)\b(" + AGG + r")(?:\((\w+)\))?\s*=\s*([\w\s]+?)(?=\s+\w+\s*=|;|/)", code
        ):
            variables = [m[2]] if m[2] else vs[1].split() if vs else []
            for v, r in zip(variables, m[3].split()):  # noqa: B905 - Python 3.9
                found[r.upper()] = m[1] + "(" + v + ")"
    return found


def row_checks(st):
    """Keep a complete subquery including its own WHERE, even if M2 split the clauses."""
    s = st["resolved"]
    code = mask(s)[0]
    if not re.search(r"(?i)\b(?:EXISTS|IN)\s*\(\s*SELECT\b", code):
        return st["conditions"]
    where = re.search(r"(?i)\bWHERE\s+", code)
    if not where:
        return st["conditions"]
    result = [r for r in st["conditions"] if r["kind"] not in ("WHERE", "HAVING")]
    depth = 0
    for m in re.finditer(r"(?i)\(|\)|;|\b(?:GROUP BY|ORDER BY)\b", code[where.end() :]):
        if m[0] == "(":
            depth += 1
        elif m[0] == ")":
            depth -= 1
        elif not depth:
            result.append(
                dict(kind="WHERE", expression=s[where.end() : where.end() + m.start()].strip())
            )
            break
    return result


def hidden_measures(st):
    text = st["resolved"]
    for cond in row_checks(st):
        if cond["kind"] not in ("WHERE", "IF", "HAVING"):
            continue
        for expr in parts(cond["expression"]):
            if re.search(r"(?i)\bEXISTS\s*\(", expr):
                yield re.sub(r"(?i)^not\s+", "", expr), "存在性"
                continue
            if re.search(r"(?i)\bin\s*\(\s*select\b", expr):
                yield expr, "名单成员"
                continue
            val = re.split(
                r"(?i)(?:[<>!=]=?|=|\b(?:GE|LE|GT|LT|EQ|BETWEEN|IN)\b)", expr, maxsplit=1
            )[0].strip(" (")
            if re.search(r"(?i)\b(" + AGG + r"|INTCK|INTNX|YRDIF)\s*\(|\w+\s*[-+*/]\s*\w", val):
                yield (
                    val.rstrip().rstrip(")")
                    + ")" * max(0, val.count("(") - val.rstrip(")").count(")")),
                    "条件计算",
                )
    for m in re.finditer(r"(?is)\bwhen\s+([^;<>]+?)\s*(?:>=|<=|>|<|=)", text):
        if re.search(r"\w\s*[+*/-]\s*\w", m[1]):
            yield m[1].strip(), "分层计算"
    if re.search(r"(?i)\binner\s+join\s*\(\s*select\s+distinct", text):
        yield text.strip(), "存在性关联"


def discover(campaign, steps, report, metadata=None, declared=None):
    metadata = metadata or {}
    declared = declared or {}
    if any("conditions" not in s for s in steps):
        steps = [s.copy() for s in steps]
        lineage(steps, metadata, campaign)
    by_id = {s["id"]: s for s in steps}
    attrs = defaultdict(dict)
    for a in report["attributes"]:
        attrs[a["version"]][a["field"]] = a
    profiles = {}
    actors = {}
    expressions = {}
    outputs = {}
    inputs = {}
    uses = defaultdict(set)
    deps = {}
    refs = {}
    checks = defaultdict(list)
    cases = defaultdict(list)
    virtual = {}
    roots = set()
    base = ""
    selected = set()
    working = set()
    terminals = {}
    # Keep each write separate, including repeated writes to WRK.BASE.
    for st in steps:
        reads = st["reads"]
        sql = st["resolved"]
        reads_by_name = {r["table"].split(".")[-1]: r["id"] for r in reads}
        for m in re.finditer(r"(?i)\b(?:FROM|JOIN)\s+([\w.]+)\s+(?:as\s+)?(\w+)", sql):
            if m[2].upper() not in STOP:
                for r in reads:
                    if r["table"] == m[1].upper() or r["table"] == "WORK." + m[1].upper():
                        reads_by_name[m[2].upper()] = r["id"]
        for r in reads:
            vid = r["id"]
            if vid not in profiles:
                fields = metadata.get(campaign + "/" + r["table"], metadata.get(r["table"], []))
                profiles[vid] = source_profile(r["table"], fields, declared)
                outputs[vid] = set(fields)
        parents = [profiles[r["id"]] for r in reads]
        for w in st["writes"]:
            if w["action"] == "delete":
                continue
            table, v = w["table"], w["id"]
            if table == "WRK.BASE":
                base = v
            if table in ("WRK.BASE", "WRK.TARGET", "WRK.CLEAN") or table.startswith("FILE:"):
                terminals[table] = v
            actors[v] = st["id"]
            inputs[v] = [r["id"] for r in reads]
            proj = attrs[v].copy()
            keep = re.search(r"(?i);\s*keep\s+([\w\s]+);", sql)
            if keep and re.match(r"(?i)\s*data\b", sql):
                for field in keep[1].upper().split():
                    proj.setdefault(field, dict(expression=field, depends=[]))
            more = extras(st)
            for f, expr in more.items():
                proj[f] = dict(expression=expr, depends=[])
            if re.search(r"(?i)\bproc\s+(?:summary|means)\b", sql):
                keys = re.findall(r"(?i);\s*(?:by|class)\s+([^;]+)", sql)
                allowed = set(keylist(" ".join(keys))) | set(more)
                proj = {f: a for f, a in proj.items() if f in allowed}
            outputs[v] = set(proj)
            if re.match(r"(?i)\s*data\b", sql):
                if keep:
                    outputs[v].intersection_update(keep[1].upper().split())
                drop = re.search(r"(?i);\s*drop\s+([\w\s]+);", sql)
                if drop:
                    outputs[v].difference_update(drop[1].upper().split())
            profiles[v] = infer(st, {f: a for f, a in proj.items() if f in outputs[v]}, parents)
            local = set(more)
            for expr, why in hidden_measures(st):
                f = "IMP_" + digest([expr, why])[:7].upper()
                proj[f] = dict(expression=expr, depends=[])
                virtual[v, f] = why

            def resolve(
                expr,
                field=None,
                hints=(),
                *,
                local=local,
                v=v,
                reads_by_name=reads_by_name,
                reads=reads,
                proj=proj,
            ):
                tokens = []
                for hit in REF.finditer(mask(expr)[0]):
                    alias = (hit[1] or "").upper()
                    name = hit[2].upper()
                    if not alias and name in STOP | {
                        "D",
                        "DT",
                        "T",
                        "EXISTS",
                        "FIRST",
                        "LAST",
                        "GE",
                        "GT",
                        "LT",
                        "LE",
                        "NE",
                        "EQ",
                    }:
                        continue
                    if name in local and not alias and name != field:
                        src = v
                    elif alias in reads_by_name:
                        src = reads_by_name[alias]
                    else:
                        opted = {d["version"] for d in hints if d["field"] == name and d["version"]}
                        if not opted:
                            opted = {r["id"] for r in reads if name in outputs.get(r["id"], ())}
                        src = (
                            next(iter(opted))
                            if len(opted) == 1
                            else reads[0]["id"]
                            if len(reads) == 1
                            else None
                        )
                        if (
                            name in proj
                            and field is None
                            and not opted
                            and not simple(proj[name]["expression"])
                        ):
                            src = v
                    if src:
                        tokens.append((hit.start(), hit.end(), (src, name)))
                return tokens

            for f, a in proj.items():
                k = (v, f)
                expr = a["expression"]
                expressions[k] = expr
                refs[k] = resolve(expr, f, a["depends"])
                deps[k] = [t[2] for t in refs[k]]
            # A CASE branch controls only its own projection, not every field in this table.
            for field, item in proj.items():
                for m in re.finditer(r"(?is)\bWHEN\s+(.+?)\s+THEN\b", item["expression"]):
                    touched = [t[2] for t in resolve(m[1], field, item["depends"])]
                    cases[v].append(("CASE " + field, inline(m[1]), touched))
            for cond in row_checks(st):
                if cond["kind"] == "GROUP BY":
                    continue
                expression = cond["expression"]
                if cond["kind"] == "IF" and re.search(
                    r"(?i)\bif\s+" + re.escape(expression) + r"\s+then\s+delete\b", sql
                ):
                    expression = "NOT (" + expression + ")"
                for clause in parts(expression):
                    touched = [t[2] for t in resolve(clause, None, cond.get("depends", ()))]
                    checks[v].append((cond["kind"], clause, touched))

    roots.update(terminals.values())
    if not roots and actors:
        roots.add(next(reversed(actors)))
    pending = list(roots)
    while pending:
        v = pending.pop()
        if v in working:
            continue
        working.add(v)
        pending.extend(inputs.get(v, []))
    for k, links in deps.items():
        if k[0] in working:
            for link in links:
                uses[link].add(k)

    def origin(k):
        seen = set()
        while k in expressions and simple(expressions[k]) and len(deps[k]) == 1 and k not in seen:
            seen.add(k)
            k = deps[k][0]
        return k

    # Don't lose identifiers or a renamed source column. Prefer the last BASE projection.
    explicit = {}
    for v in sorted(roots, key=lambda t: (t != base, not t.startswith("WRK."), t)):
        for f in sorted(outputs.get(v, ())):
            k = (v, f)
            if k not in expressions or f == "*":
                continue
            if v != base and origin(k) in explicit:
                continue
            explicit.setdefault(origin(k), k)
            selected.add(k)
    selected.update(k for k in virtual if k[0] in working)
    decisions = defaultdict(list)
    for v in sorted(set(checks) | set(cases)):
        checks_for_step = checks[v] + cases[v]
        if v not in working:
            continue
        for op, clause, touched in checks_for_step:
            for t in touched:
                k = origin(t)
                decisions[k].append(dict(step=actors[v], op=op, text=clause))
                if k in expressions and k not in explicit:
                    selected.add(k)
    reached = set()
    stack = list(selected)
    while stack:
        k = stack.pop()
        if k in reached:
            continue
        reached.add(k)
        stack.extend(deps.get(k, ()))
    for k in reached:
        if k in expressions and not simple(expressions[k]) and k not in explicit:
            selected.add(k)
    # Keep low-value computed nodes available for reversible manual promotion.
    for k, expr in expressions.items():
        if k not in explicit and not simple(expr) and k not in virtual and k[1] != "*":
            selected.add(k)

    candidates = []
    for key in sorted(selected):
        v, f = key
        if key not in expressions:
            continue
        seen = set()
        sources = set()
        risk = []
        expansions = 0

        def expand(k, trail=(), *, sources=sources, seen=seen, risk=risk):
            nonlocal expansions
            expansions += 1
            t, col = k
            if k not in expressions:
                field = t.split("@")[0] + "." + col
                sources.add(field)
                if t in actors or t.startswith("WORK.") or col == "*":
                    risk.append("未定位输入 " + field)
                return field
            if k in trail or len(trail) > 90 or expansions > 300:
                risk.append("循环或过深引用，需核对")
                return "?" + col
            seen.add(k)
            expr = expressions[k]
            for start, end, dep in reversed(refs[k]):
                value = expand(dep, trail + (k,))
                if not simple(expr) and dep in expressions and not simple(expressions[dep]):
                    value = "(" + value + ")"
                expr = expr[:start] + value + expr[end:]
                if len(expr) > 12000:
                    risk.append("表达式过长，保留原式")
                    return expressions[k]
            if simple(expr) and not refs[k] and not expr.isdigit():
                risk.append("未定位取值 " + expr)
            return inline(expr)

        formula = expand(key)
        root = origin(key)
        why = decisions[root]
        shape = (
            "Implicit"
            if key in virtual
            else "Explicit"
            if v in roots and f in outputs[v]
            else "Intermediate"
        )
        kind = "Source" if root not in expressions and sources else "Derived"
        if f in KEY_NAMES or f in profiles[v]["keys"] and simple(expressions[key]):
            kind = "Identifier"
        elif EXEC.match(f):
            kind = "Campaign"
        elif TECH.match(f):
            kind = "Technical"
        elif (
            key in virtual
            and virtual[key] in ("存在性", "存在性关联", "名单成员")
            or kind != "Source"
            and (f.endswith(("_FLAG", "_FLG", "_OK")) or f.startswith(("IS_", "HAS_")))
        ):
            kind = "Flag"
        grain = profiles[v]
        risk.extend(grain["risks"])
        ordered = list(
            dict.fromkeys(t for t, _ in sorted(seen, key=lambda x: (int(actors[x[0]][1:]), x)))
        )
        rules = []
        aggregated = any(re.search(r"(?i)\b" + AGG + r"\s*\(", expressions[k]) for k in seen)
        at_agg = next(
            (
                t
                for t in ordered
                if any(
                    i == t and re.search(r"(?i)\b" + AGG + r"\s*\(", expressions[i, j])
                    for i, j in seen
                )
            ),
            None,
        )
        for t in ordered:
            st = by_id[actors[t]]
            sql = st["resolved"]
            if re.search(
                r"(?i)\b(?:MERGE|UNION|DISTINCT|NODUPKEY|RETAIN|HASH|RANK|LAG|TRANSPOSE|FIRST\.|LAST\.|THEN\s+\w+\s*=|RUNNING_SUM)\b",
                sql,
            ):
                risk.append(st["id"] + " · 去重、条件或状态处理需复核")
            if re.search(r"(?i)\bproc\s+(?:summary|means)\b", sql):
                risk.append(st["id"] + " · 核对 CLASS 缺失键、格式及汇总层级")
            if re.search(r"(?i)\bJOIN\b", sql):
                risk.append(st["id"] + " · 关联基数待核实")
            for op, clause, _touched in checks[t]:
                if op == "ON":
                    role = (
                        "Scope"
                        if at_agg and ordered.index(t) <= ordered.index(at_agg)
                        else "Eligibility"
                    )
                elif op == "HAVING":
                    role = "Eligibility"
                elif at_agg and ordered.index(t) <= ordered.index(at_agg):
                    role = "Scope"
                elif key in virtual and t == v:
                    role = "Eligibility"
                elif op == "IF" and re.search(r"(?i)\bthen\s+(?!delete)\w+\s*=", sql):
                    role = "Execution"
                else:
                    role = "Eligibility"
                rules.append(dict(step=st["id"], op=op, text=clause, role=role))
        for item in why:
            if not any(r["step"] == item["step"] and r["text"] == item["text"] for r in rules):
                rules.append(
                    dict(
                        **item,
                        role="Execution" if item["op"].startswith("CASE ") else "Eligibility",
                    )
                )
        if re.search(r"(?i)\bCOUNT\s*\(\s*\*\s*\)", formula):
            for t in ordered:
                for incoming in inputs.get(t, []):
                    if incoming not in actors:
                        sources.add(incoming.split("@")[0] + ".*")
        if key in virtual:
            risk.append("隐含表达式，核实输入范围和缺失值语义")
        if not sources:
            risk.append("无明确源字段")
        if "CONDITIONAL(" in formula or "RUNNING_SUM(" in formula:
            risk.append("跨行或条件赋值，核实完整代码")
        if root in expressions and simple(expressions[root]):
            risk.append("投影待核实")
        points = []
        if shape == "Explicit":
            points.append(("业务输出", 25))
        if why or key in virtual:
            points.append(("参与条件", 25))
        if grain["entity"] != "Unknown":
            points.append(("可推断主体", 15))
        if aggregated or kind == "Source" or key in virtual:
            points.append(("度量或直接取值", 15))
        if len(uses[root]) > 1:
            points.append(("多处引用", 5))
        if key not in reached:
            points.append(("未影响主要输出", -40))
        if kind in ("Identifier", "Campaign", "Technical"):
            points.append(("标识或执行辅助", -50))
        if shape == "Intermediate" and not why and not aggregated and len(uses[root]) <= 1:
            points.append(("局部运算", -25))
        score = sum(p[1] for p in points)
        keep = (
            kind in ("Source", "Derived", "Flag")
            and (shape != "Intermediate" or score >= 40)
            and key in reached
        )
        name = f if shape != "Implicit" else virtual[key] + " · " + expressions[key][:64]
        path = by_id[actors[v]]
        candidates.append(
            dict(
                id=digest([campaign, v, f])[:18],
                campaign=campaign,
                table=v.split("@")[0],
                version=v,
                field=f,
                name=name,
                shape=shape,
                kind=kind,
                keep=keep,
                entity=grain["entity"],
                keys=grain["keys"],
                grain=grain,
                hasDag=f in attrs[v],
                inferred_inputs=[
                    dict(
                        version=source,
                        table=source.split("@")[0],
                        field=column,
                        step=actors.get(source),
                    )
                    for source, column in deps.get(key, ())
                    if (source, column) != key and source
                ]
                if f not in attrs[v]
                else [],
                sources=sorted(sources),
                formula=formula,
                expression=expressions[key],
                rules=rules,
                score=score,
                reasons=points,
                risks=list(dict.fromkeys(risk)),
                step=actors[v],
                steps=[actors[t] for t in ordered],
                path=path["path"],
                line=path["line"],
                usage=len(uses[root]),
                origin=actors.get(root[0]),
                aggStep=actors.get(at_agg),
            )
        )
    return dict(
        candidates=candidates,
        base=base,
        profiles=profiles,
        writes=actors,
        steps={
            i: {k: s[k] for k in ("path", "line", "original", "resolved", "chain")}
            for i, s in by_id.items()
        },
    )
