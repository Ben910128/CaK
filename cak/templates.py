"""Conservative structural grouping. A shared signature is a proposal, never an approval."""

import re
from collections import defaultdict

from .project import digest


def normalized(text):
    # A quoted business code is case sensitive. Uppercase SAS identifiers only.
    tokens = re.findall(r"""'(?:''|[^'])*'|"(?:""|[^"])*"|[\w.]+|>=|<=|<>|!=|\S""", text)
    return " ".join(t if t[0] in "'\"" else t.upper() for t in tokens)


def canonical(candidate, steps):
    params = {}

    def param(key, value, kind="Attribute", unit=""):
        name = key
        i = 1
        while name in params and params[name]["value"] != value:
            i += 1
            name = key + "_" + str(i)
        params[name] = dict(
            value=value, kind=kind, unit=unit, type="Integer" if isinstance(value, int) else "Text"
        )
        return "$" + name

    # Only dates observed at a runtime macro reference may disappear from instance identity.
    observed = set()
    for sid in candidate["steps"]:
        source = steps[sid]
        if re.search(r"(?i)&(?:AS_?OF(?:_DATE)?|BIZ_DT|RUN_DATE)\b", source["original"]):
            for date in re.findall(
                r"""(?i)['"](\d{1,2}[a-z]{3}\d{4})['"]d\b""", source["resolved"]
            ):
                if date.upper() not in source["original"].upper():
                    observed.add(date.upper())

    def dates(text):
        return re.sub(
            r"""(?i)["'](\d{1,2}[A-Z]{3}\d{4})["']\s*D\b""",
            lambda m: (
                param("AS_OF_DATE", m[1].upper(), "Runtime", "SAS Date")
                if m[1].upper() in observed
                else m[0]
            ),
            text,
        )

    formula = dates(normalized(candidate["formula"]))
    formula = re.sub(
        r"\( ((?:SUM|MIN|MAX|COUNT|MEAN|AVG) \( (?:DISTINCT )?[\w.]+ \)) \)", r"\1", formula
    )
    scope = []
    windows = defaultdict(set)
    for rule in candidate["rules"]:
        if rule["role"] not in ("Scope", "Calculation"):
            continue
        text = dates(normalized(rule["text"]))
        if not re.search(r"\bJOIN\b", steps[rule["step"]]["resolved"], re.I):
            text = re.sub(r"^[A-Z_]\w*\.([A-Z_]\w*)\b", r"\1", text)
        relative = re.fullmatch(r"(\w+) (>=|<=|>|<) (\d+)", text)
        if relative:
            assignment = re.search(
                r"""(?i);\s*"""
                + re.escape(relative[1])
                + r"""\s*=\s*(\w+)\s*-\s*(["']\d{1,2}[A-Z]{3}\d{4}["']d)\s*;""",
                steps[rule["step"]]["resolved"],
            )
            if assignment:
                text = (
                    assignment[1].upper()
                    + " "
                    + relative[2]
                    + " "
                    + dates(assignment[2])
                    + " + "
                    + relative[3]
                )
        date = r"(\$AS_OF_DATE(?:_\d+)?)"
        both = re.fullmatch(r"(\w+) BETWEEN " + date + r" AND \2 \+ (\d+)", text)
        one = re.fullmatch(r"(\w+) (>=|<=|>|<) " + date + r"(?: \+ (\d+))?", text)
        if both:
            windows[both[1], both[2]].update([(">=", 0), ("<=", int(both[3]))])
        elif one:
            windows[one[1], one[3]].add((one[2], int(one[4] or 0)))
        else:
            currency = re.fullmatch(r"""(CURRENCY|CCY|CURRENCY_CD) = ['"]([A-Z]{3})['"]""", text)
            if currency:
                text = currency[1] + " = " + param("CURRENCY", currency[2])
            term = re.fullmatch(r"(TERM_MONTHS?|TENOR|TERM_DAYS) (>=|<=|=) (\d+)", text)
            if term:
                text = term[1] + " " + term[2] + " " + param(term[1] + "_LIMIT", int(term[3]))
            codes = re.fullmatch(
                r"""(PRODUCT_CD|PRODUCT_ID|CURRENCY|CCY)"""
                r""" IN \( (['"][\w]+['"](?: , ['"]\w+['"])*) \)""",
                text,
            )
            if codes:
                text = (
                    codes[1]
                    + " IN "
                    + param(codes[1] + "_SET", sorted(set(re.findall(r"\w+", codes[2]))))
                )
            scope.append(text)
    for (field, anchor), bounds in sorted(windows.items()):
        for sign, value in sorted(bounds):
            offset = param("WINDOW_DAYS", value, unit="day") if sign in ("<", "<=") else str(value)
            scope.append(field + " " + sign + " " + anchor + " + " + offset)
    # Retain order-sensitive, conditional and pre-aggregate row operations as barriers.
    barriers = []
    for sid in candidate["steps"]:
        sql = steps[sid]["resolved"]
        if re.search(
            r"(?i)\b(?:merge|union|nodupkey|retain|hash|lag|transpose|rank|first\.|last\.|then\s+\w+\s*=|select\s+distinct)\b",
            sql,
        ):
            barriers.append(digest(normalized(sql)))
        if re.search(r"(?i)\b(?:weight|freq|lag\d+|point|where\s*=|firstobs|obs\s*=)\b", sql):
            barriers.append(digest(normalized(sql)))
        if (
            candidate["aggStep"]
            and int(sid[1:]) <= int(candidate["aggStep"][1:])
            and re.search(r"(?i)\bjoin\b", sql)
        ):
            barriers.append(digest(normalized(sql)))
    if "?" in formula or not candidate["sources"] or candidate["entity"] == "Unknown":
        barriers.append(candidate["id"])
    # Resolve aliases on plain group projections, keeping actual grain on the candidate.
    keys = candidate["keys"][:]
    if (
        keys
        and len(keys) == 1
        and candidate["entity"] in ("Customer", "Account", "Contract")
        and not candidate.get("changedGrain")
    ):
        keys = [candidate["entity"] + "_KEY"]
    return dict(
        formula=formula,
        scope=sorted(scope),
        entity=candidate["entity"],
        keys=keys,
        sources=candidate["sources"],
        kind=candidate["kind"],
        barriers=barriers,
        split=candidate.get("split", ""),
    ), params


def collect(campaigns, decision):
    groups = {}
    members = {}
    for data in campaigns.values():
        for a in data["candidates"]:
            if not a["keep"]:
                continue
            logic, params = canonical(a, data["steps"])
            a["params"] = params
            a["lineage"] = digest(a["sources"])[:16]
            tid = "TPL_" + digest(logic)[:16]
            a["template"] = tid
            members[a["id"]] = a
            g = groups.setdefault(
                tid, dict(id=tid, logic=logic, name=a["name"], members=[], parameters={}, risks=[])
            )
            g["members"].append(a["id"])
            g["risks"] = list(dict.fromkeys(g["risks"] + a["risks"]))
            for key, p in params.items():
                spec = g["parameters"].setdefault(
                    key,
                    dict(
                        name=key,
                        kind=p["kind"],
                        unit=p["unit"],
                        type="Set" if isinstance(p["value"], list) else p["type"],
                        values=[],
                    ),
                )
                if p["value"] not in spec["values"]:
                    spec["values"].append(p["value"])
    instances = {}
    for g in groups.values():
        rows = [members[mid] for mid in g["members"]]
        g["campaigns"] = sorted({a["campaign"] for a in rows})
        g["basis"] = digest([g, [(a["basis"], a["review"], a["params"]) for a in rows]])
        g["ready"] = all(a["review"] and a["review"]["confirmed"] for a in rows)
        g["review"] = decision("M4", g["basis"])
        if g["review"]:
            edit = g["review"]["edit"]
            g["name"] = edit["name"]
            for key, p in edit["parameters"].items():
                g["parameters"][key].update(p)
        g["instances"] = []
        for a in rows:
            spec = g["parameters"]
            bindings = {
                k: p["value"] for k, p in a["params"].items() if spec[k]["kind"] != "Runtime"
            }
            values = {spec[k]["name"]: value for k, value in bindings.items()}
            iid = "ATR_" + digest([g["id"], bindings])[:16]
            if iid not in g["instances"]:
                g["instances"].append(iid)
            a["instance"] = iid
            obj = instances.setdefault(
                iid,
                dict(
                    id=iid,
                    template=g["id"],
                    members=[],
                    values=values,
                    bindings=bindings,
                    name=g["name"],
                    entity=a["entity"],
                    keys=a["keys"],
                    kind=a["kind"],
                    sources=a["sources"],
                    formula=g["logic"]["formula"],
                    ready=bool(g["review"] and g["review"]["confirmed"]),
                ),
            )
            obj["members"].append(a["id"])
    return list(groups.values()), list(instances.values()), members
