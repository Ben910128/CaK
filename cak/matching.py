"""Local Schema Matching v0.3 and AMP catalog snapshots. Never write back to either."""

import csv
import io
import re
from collections import defaultdict

from .project import digest
from .templates import normalized

FILES = {"mapping": "mapping_reviewed.csv", "catalog": "attributes.csv"}
REQUIRED = {
    "mapping": {"old_table", "old_col", "new_table", "new_col", "mapping_type", "review_decision"},
    "catalog": {"attr_code", "name_cn", "grain", "status"},
}


def parse_csv(kind, text):
    if kind not in REQUIRED or not isinstance(text, str) or len(text.encode()) > 3000000:
        raise ValueError("仅接受 3 MB 内的 UTF-8 CSV 快照")
    reader = csv.DictReader(io.StringIO(text.lstrip("\ufeff")))
    names = [n.strip().lower() for n in reader.fieldnames or []]
    if len(set(names)) != len(names) or not REQUIRED[kind].issubset(names):
        raise ValueError("请检查列名，需要 " + ", ".join(sorted(REQUIRED[kind])))
    reader.fieldnames = names
    rows = []
    codes = set()
    for i, row in enumerate(reader, 2):
        if None in row or None in row.values():
            raise ValueError(f"第 {i} 行 CSV 列数不符")
        r = {k: v.strip() for k, v in row.items() if v.strip()}
        if kind == "catalog":
            code = r.get("attr_code", "").upper()
            if not code or code in codes or not all(r.get(k) for k in REQUIRED[kind]):
                raise ValueError(f"第 {i} 行目录缺少必填值或编码重复")
            codes.add(code)
        elif not r.get("old_col") and r.get("mapping_type") != "NEW_ONLY":
            raise ValueError(f"第 {i} 行缺少 old_col")
        rows.append(r)
    if not rows:
        raise ValueError("CSV 为空")
    return rows


def key(r, t, f):
    return (r.get(t, "") + "." + r.get(f, "")).upper()


def suggest(instances, members, templates, library, decision):
    mapped = defaultdict(list)
    catalog = library.get("catalog", [])
    for r in library.get("mapping", []):
        mapped[key(r, "old_table", "old_col")].append(r)
    bycol = defaultdict(list)
    byname = defaultdict(list)
    bylogic = defaultdict(list)
    byid = defaultdict(list)
    index = {g["id"]: g for g in templates}
    entries = {r["attr_code"]: r for r in catalog}
    for r in catalog:
        if r.get("phys_column"):
            bycol[key(r, "phys_table", "phys_column")].append(r)
        for k in ("metric", "name_cn", "attr_code", "phys_column"):
            if r.get(k):
                byname[r[k].upper()].append(r)
        if r.get("tech_logic"):
            bylogic[normalized(r["tech_logic"])].append(r)
        if r.get("instance_id"):
            byid[r["instance_id"]].append(r)
    signature = digest(library)
    for obj in instances:
        g = index[obj["template"]]
        obj["basis"] = digest([obj, g["basis"], g["review"], signature])
        obj["mapping"] = []
        hits = {}

        def add(rows, reason, level, hits=hits):
            for r in rows:
                k = r["attr_code"]
                h = hits.setdefault(
                    k, dict(code=k, name=r["name_cn"], score=0, reasons=[], risks=[])
                )
                h["score"] = max(level, h["score"])
                if reason not in h["reasons"]:
                    h["reasons"].append(reason)

        for field in obj["sources"]:
            add(bycol[field], "物理来源列一致", 85 if obj["kind"] == "Source" else 35)
            for m in mapped[field]:
                approved = m.get("review_decision", "").upper()
                new = (m.get("final_new_col") or m.get("new_col", "")).upper()
                if approved == "CHANGED" and not m.get("final_new_col"):
                    new = ""
                target = (m.get("new_table", "") + "." + new).upper()
                valid = bool(
                    m.get("new_table")
                    and new
                    and approved in ("CHANGED", "CONFIRMED")
                    and m.get("mapping_type")
                    in ("IDENTICAL", "TRANSFORMED", "CODE_MAPPED", "CROSS_TABLE", "SPLIT_MERGE")
                )
                match = dict(
                    source=field,
                    target=target,
                    usable=valid,
                    type=m.get("mapping_type"),
                    decision=approved,
                    run=m.get("run_id"),
                    transform=m.get("transform_id"),
                    note=m.get("review_note"),
                )
                obj["mapping"].append(match)
                if valid:
                    direct = match["type"] == "IDENTICAL" and obj["kind"] == "Source"
                    add(bycol[target], "已审核映射 · " + match["type"], 90 if direct else 40)
        add(bylogic[normalized(obj["formula"])], "计算表达式一致，需核对范围及参数", 75)
        add(byid[obj["id"]], "实例标识一致", 98)
        for name in {obj["name"]} | {members[mid]["field"] for mid in obj["members"]}:
            add(byname[name.upper()], "名称或指标代码一致", 30)
        for hit in hits.values():
            hit["risks"] = conflicts(obj, entries[hit["code"]])
            if hit["risks"]:
                hit["score"] = min(hit["score"], 20)
        obj["matches"] = sorted(hits.values(), key=lambda h: (-h["score"], h["code"]))[:15]
        obj["review"] = decision("M5", obj["basis"])
    return signature


def conflicts(obj, entry):
    reasons = []
    if entry["status"].upper() != "ONLINE":
        reasons.append("目录属性未上线")
    grain = re.split(r"[,+| ]+", entry["grain"].upper())
    if grain not in ([obj["entity"].upper()], obj["keys"]) or (
        len(obj["keys"]) > 1 and grain != obj["keys"]
    ):
        reasons.append("统计粒度不一致或未映射")
    if entry.get("instance_id") and obj["id"] != entry["instance_id"]:
        reasons.append("实例参数或模板不同")
    if entry.get("agg") and not re.search(
        r"\b" + re.escape(entry["agg"].upper()) + r"\s*\(", obj["formula"]
    ):
        reasons.append("聚合方式需核对")
    bindings = obj.get("bindings", obj.get("values", {}))
    if (
        entry.get("tech_logic")
        and normalized(entry["tech_logic"]) != normalized(obj["formula"])
        and obj.get("kind") != "Source"
    ):
        reasons.append("目录计算表达式不同")
    if (
        entry.get("window")
        and "WINDOW_DAYS" in bindings
        and str(bindings["WINDOW_DAYS"]) not in re.findall(r"\d+", entry["window"])
    ):
        reasons.append("统计窗口不同")
    if entry.get("currency") and bindings.get("CURRENCY") != entry["currency"]:
        reasons.append("币种不同")
    return reasons
