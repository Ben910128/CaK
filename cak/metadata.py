"""One physical dictionary per Campaign, one logical schema per dated shared table."""

import csv
import io
import re
import uuid
from datetime import datetime

from .intake import load, local, remote_path, save
from .project import digest, now

PRIVATE = {"WRK", "OUT", "SEN"}
FIELDS = ["name", "label", "type", "length", "format", "informat", "varnum"]
VALID = re.compile(r"[A-Z_][A-Z_0-9]{0,7}\.[A-Z_][A-Z_0-9]{0,31}")


def logical(table):
    if table.partition(".")[0] in PRIVATE | {"WORK"}:
        return table
    m = re.fullmatch(r"(.+\.[A-Z_]\w*?)_?((?:19|20)\d{4}(?:\d{2})?)", table)
    if m:
        try:
            date = m[2]
            fmt = "%Y%m" if len(date) == 6 else "%Y%m%d"
            if datetime.strptime(date, fmt).strftime(fmt) == date:
                return m[1]
        except ValueError:
            pass
    return table


def scope(c, t, private=PRIVATE):
    return c + "/" + t if t.partition(".")[0] in private else logical(t)


def column(row):
    return {key: str(row.get(key) or "").strip() for key in FIELDS}


def referenced(steps):
    return {
        r["table"] for s in steps for r in s["reads"] + s["writes"] if VALID.fullmatch(r["table"])
    }


def schema_snapshot(p, c, tables):
    keys = set(tables) | {c + "/" + t for t in tables} | {logical(t) for t in tables}
    return {
        name: {k: v for k, v in data.items() if k in keys}
        for name, data in (("columns", p.meta), ("keys", p.keys), ("details", p.details))
    }


def review(p, c, res, report):
    final = {}
    for s in res["steps"]:
        for w in s["writes"]:
            final[w["table"]] = w["id"] if w["action"] != "delete" else None
    inferred = {}
    for a in report["attributes"]:
        if final.get(a["table"]) == a["version"]:
            inferred.setdefault(a["table"], []).append(a["field"])
    refs = referenced(res["steps"])
    extra = {k[len(c) + 1 :] for k in p.details if k.startswith(c + "/")}
    out = []
    for t in sorted(refs | extra):
        key = next((k for k in (c + "/" + t, t, logical(t)) if k in p.details), None)
        work = t.startswith("WORK.")
        cols = p.details.get(key, []) if not work else []
        found = inferred.get(t, [])
        physical = {f["name"] for f in cols}
        compare = cols and final.get(t)
        out.append(
            dict(
                table=t,
                logical=logical(t),
                referenced=t in refs,
                source=p.origins.get(key, t) if cols else "",
                columns=cols,
                inferred=found,
                onlyPhysical=sorted(physical - set(found)) if compare else [],
                onlyCode=sorted(set(found) - physical - {"*"}) if compare else [],
                status="静态推断"
                if work
                else "缺少结构"
                if not cols
                else "复用"
                if p.origins.get(key, t) != t
                else "已采集",
            )
        )
    return out


def request(root, c, x, export, force=False, extra=""):
    private = PRIVATE | set(extra.upper().replace(",", " ").split())
    if any(not re.fullmatch("[A-Z_][A-Z_0-9]{0,7}", lib) or lib == "WORK" for lib in private):
        raise ValueError("仅可添加有效的 SAS Libref，WORK 不可采集")
    if not export:
        raise ValueError("请先在环境设置填写 SAS 和 SFTP 均可访问的输出目录")
    export = remote_path(export)
    if re.search(r"['%&;]", export):
        raise ValueError("Metadata 输出目录含特殊字符")
    request_id = uuid.uuid4().hex
    path = export + "/cak_" + request_id + ".csv"
    targets = {}
    for r in x["schema"]:
        t = r["table"]
        if (
            r["referenced"]
            and VALID.fullmatch(t)
            and t.partition(".")[0] not in private | {"WORK"}
            and (force or not r["columns"])
        ):
            targets[r["logical"]] = max(t, targets.get(r["logical"], t))
    tables = sorted(targets.values())
    terms = ["libname in (" + ",".join("'" + name + "'" for name in sorted(private)) + ")"]
    for t in tables:
        lib, mem = t.split(".")
        terms.append(f"(libname='{lib}' and memname='{mem}')")
    where = "\n      or ".join(terms)
    tmp = "_cak_" + request_id[:18]
    fileref = "c" + request_id[:7]
    sas = f"""/* Run once in the same SAS session after assigning librefs. No business rows. */
proc sql;
  create table work.{tmp} as
    select '{request_id}' as request_id length=32,
           libname, memname, memtype, varnum, name, type, length, label, format, informat
    from dictionary.columns
    where memtype in ('DATA','VIEW') and (
      {where})
    order by libname, memname, varnum;
quit;
filename {fileref} '{path}' encoding='utf-8';
proc export data=work.{tmp} outfile={fileref} dbms=csv replace;
  putnames=yes;
run;
filename {fileref} clear;
proc datasets lib=work nolist;
  delete {tmp};
quit;
"""
    unresolved = [v["name"] for v in x["result"]["variables"] if v["value"] is None and v["nodes"]]
    info = dict(
        id=request_id,
        campaign=c,
        path=path,
        shared=tables,
        full=sorted(private),
        unresolved=unresolved,
        ticket=x["ticket"],
        preview=x["preview"],
        sas=sas,
        force=force,
    )
    file = local(root, ".cak/requests/" + request_id + ".sas")
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_text(sas, encoding="utf8")
    info["file"] = str(file)
    save(root, "requests/" + digest(c), info)
    return info


def pending(root, c, x):
    req = load(root, "requests/" + digest(c), None)
    if not req or req["ticket"] != x["ticket"] or req["preview"] != x["preview"]:
        raise ValueError("尚未生成采集程序或项目已变化，请重新生成")
    return req


def ingest(root, req, data):
    reader = csv.DictReader(io.StringIO(data.decode("utf-8-sig"), newline=""))
    if not reader.fieldnames:
        raise ValueError("Metadata CSV 为空")
    reader.fieldnames = [s.strip().lower() for s in reader.fieldnames]
    if not set(FIELDS + ["libname", "memname", "request_id"]) <= set(reader.fieldnames) or len(
        set(reader.fieldnames)
    ) != len(reader.fieldnames):
        raise ValueError("请使用本次生成程序导出的完整 CSV")
    groups = {}
    seen = set()
    for n, row in enumerate(reader, 2):
        lib = (row["libname"] or "").strip().upper()
        t = lib + "." + (row["memname"] or "").strip().upper()
        if (
            None in row
            or None in row.values()
            or row["request_id"].strip() != req["id"]
            or not VALID.fullmatch(t)
            or lib not in req["full"]
            and t not in req["shared"]
        ):
            raise ValueError(f"第 {n} 行请求标识、表范围或列数不匹配")
        f = column(row)
        f["name"] = f["name"].upper()
        if (
            not f["name"]
            or not f["varnum"].isdigit()
            or not f["length"].isdigit()
            or int(f["varnum"]) < 1
            or int(f["length"]) < 1
            or f["type"].lower() not in ("char", "num")
            or (t, f["name"]) in seen
            or (t, int(f["varnum"])) in seen
        ):
            raise ValueError(f"第 {n} 行重复或字段属性无效")
        seen.update([(t, f["name"]), (t, int(f["varnum"]))])
        groups.setdefault(t, []).append(f)
    if not groups:
        raise ValueError("未采集到任何字段，请核实当前会话中的 Libref")
    cache = load(root, "dictionary", {})
    # A refresh replaces the current Campaign's full-library view only.
    for key in list(cache):
        if (
            key.startswith(req["campaign"] + "/")
            and key.rsplit("/", 1)[1].partition(".")[0] in req["full"]
        ):
            del cache[key]
    for t, cols in groups.items():
        key = scope(req["campaign"], t, req["full"])
        if key in cache and t in req["shared"] and not req["force"]:
            raise ValueError("公共结构已更新，请重新生成请求")
        ordered = sorted(cols, key=lambda f: int(f["varnum"]))
        cache[key] = dict(table=t, columns=ordered)
    missing = sorted(set(req["shared"]) - groups.keys())
    absent = sorted(set(req["full"]) - {t.split(".")[0] for t in groups})
    result = dict(
        tables=len(groups),
        columns=len(seen) // 2,
        missing=missing,
        absent=absent,
        request=req["id"],
        time=now(),
    )
    save(
        root,
        "requests/" + req["id"],
        dict(
            result=result,
            request=req,
            schemas={t: cache[scope(req["campaign"], t, req["full"])] for t in groups},
        ),
    )
    save(root, "dictionary", cache)
    return result
