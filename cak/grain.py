"""Evidence for row identity. Presence of a customer column never proves uniqueness."""

import re

KEYS = {
    "Customer": ("CUST_ID", "CUSTOMER_ID", "CLIENT_ID", "CIF", "CIF_ID", "CUSTOMER_NO"),
    "Account": ("ACCOUNT_ID", "ACCT_ID", "ACCOUNT_NO", "ACCT_NO"),
    "Contract": ("CONTRACT_ID", "CONTRACT_NO", "CONTRACT_NUM"),
    "Card": ("CARD_ID", "CARD_NO"),
    "Product": ("PRODUCT_ID", "PRODUCT_CD"),
    "Household": ("HOUSEHOLD_ID",),
}
ENTITIES = tuple(KEYS) + ("Composite", "Unknown", "Population")


def entity(keys):
    kinds = [name for name, names in KEYS.items() if set(keys).intersection(names)]
    if len(kinds) > 1:
        return "Composite"
    return kinds[0] if kinds else "Unknown"


def keylist(text):
    return [
        x.split(".")[-1]
        for x in re.split(r"[\s,]+", text.upper().strip())
        if x and x not in ("DESCENDING", "ASCENDING", "NOTSORTED")
    ]


def profile(keys, reason, proven=False, risks=(), subject=None):
    return dict(
        entity=subject or entity(keys),
        keys=keys,
        evidence=reason,
        unique=bool(proven and not risks),
        risks=list(dict.fromkeys(risks)),
    )


def source_profile(table, fields, declared):
    if table in declared:
        return profile(declared[table], "元数据声明键 · " + table, True)
    possible = [k for names in KEYS.values() for k in names if k in fields]
    preferred = next(
        (k for k in possible if k.startswith(("CONTRACT", "ACCOUNT", "ACCT_", "CARD_"))), None
    )
    if preferred:
        possible = [preferred]
    return profile(possible, "输入列推断 · " + table, False, ["未提供唯一键证据"])


def infer(st, output, parents):
    sql = st["resolved"].upper()
    inherited = parents[0] if parents else profile([], "没有可识别输入")
    risks = []
    if len(parents) > 1:
        # Even a declared key is not proof that this particular join uses that key.
        risks.append("多表输入，核对连接键、基数与重复行")
    if re.search(r"\b(?:MERGE|UNION|OUTPUT(?!\s+OUT\s*=)|TRANSPOSE|RETAIN|LAG|HASH)\b", sql):
        risks.append("多行或跨行处理，核对排序、输出和重复记录")
    group = re.search(r"\bGROUP\s+BY\s+(.+?)(?=\b(?:HAVING|ORDER\s+BY)\b|;|$)", sql, re.S)
    agg = re.search(r"\b(?:SUM|COUNT|MAX|MIN|AVG|MEAN|STD)\s*\(", sql)
    by = re.search(r"(?:^|;)\s*BY\s+([^;]+)", sql)
    cl = re.search(r"(?:^|;)\s*CLASS\s+([^;]+)", sql)
    how = ""
    keys = []
    if group and agg:
        how = "GROUP BY"
        keys = keylist(group[1])
        for field, item in output.items():
            expr = item["expression"].upper()
            if (
                field not in keys
                and not re.search(r"\b(?:SUM|COUNT|MAX|MIN|AVG|MEAN|STD)\s*\(", expr)
                and expr.split(".")[-1] not in keys
            ):
                risks.append("投影含未分组字段，可能出现 SQL remerge")
    elif re.search(r"\bPROC\s+(SUMMARY|MEANS)\b", sql) and (cl or by):
        how = "CLASS" if cl else "BY"
        keys = keylist((cl or by)[1])
        if cl and "MISSING" not in sql:
            risks.append("CLASS 默认排除缺失分组值")
        if cl and ("NWAY" not in sql or by):
            risks.append("核对 CLASS 汇总层级和 BY 组合")
    elif by and "NODUPKEY" in sql:
        keys = keylist(by[1])
        how = "NODUPKEY"
    elif by:
        gate = re.search(r";\s*IF\s+(FIRST|LAST)\.(\w+)\s*;", sql)
        order = keylist(by[1])
        if gate and gate[2] in order:
            how = "BY + " + gate[1]
            keys = order[: order.index(gate[2]) + 1]
            risks.append("需确认 BY 输入顺序及缺失键")
    if (
        not how
        and agg
        and re.search(r"\bSELECT\s+(?:DISTINCT\s+)?(?:SUM|COUNT|MAX|MIN|AVG|MEAN)\(", sql)
        and not group
    ):
        return profile([], "未分组聚合", False, risks + ["核对是否回并明细"], "Population")
    if not how:
        keys = inherited["keys"][:]
        risks.extend(inherited["risks"])
    rename = {
        v["expression"].upper().split(".")[-1]: k
        for k, v in output.items()
        if re.fullmatch(r"[\w.]+", v["expression"])
    }
    original_keys = keys[:]
    keys = [rename.get(k, k) if k not in output else k for k in keys]
    if not keys or not all(k in output for k in keys):
        risks.append("输出键不完整，需核实粒度")
        if not how:
            keys = [k for names in KEYS.values() for k in names if k in output]
    if not how and any(
        k in output and not re.fullmatch(r"[\w.]+", output[k]["expression"]) for k in keys
    ):
        risks.append("键被重新计算")
    subject = entity(original_keys) if how else inherited["entity"]
    if (
        not how
        and original_keys
        and not set(keys).issubset({rename.get(k, k) for k in original_keys} | set(original_keys))
    ):
        subject = "Unknown"
    if subject == "Unknown":
        subject = entity(keys)
    return profile(
        keys,
        (how + " · " + ", ".join(original_keys))
        if how
        else "沿用输入 · " + inherited["evidence"].replace("沿用输入 · ", ""),
        bool(how or inherited["unique"]),
        risks,
        subject,
    )
