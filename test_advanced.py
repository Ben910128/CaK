"""Run the four isolated SAS draft evaluations. Only the Python analyzer runs."""
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
from copy import deepcopy
from pathlib import Path

from cak.agent import Agent

HOME = Path(__file__).resolve().parent
CASES = {
    "deposit/campaign1": ("TERM_CONTRACT", "principal", "sum", "50000", "Log", 15),
    "deposit/campaign2": ("DAILY_BALANCE", "closing_bal", "avg", "25000", "Log", 24),
    "wealth/campaign3": ("FUND_POSITION", "market_value", "sum", None, "入口", 13),
    "wealth/campaign4": ("BOND_LOT", "face_value", "max", None, "冲突", 12),
}
CHANNEL_FIELDS = {"CUST_ID", "DESTINATION", "OFFER_ID", "SEND_KEY"}


def field_path(x):
    # Follow the value chain only. Row filters are tested independently.
    by_id = {(a["version"], a["field"]): a for a in x["report"]["attributes"]}
    key = ("WRK.CLEAN@1", "METRIC_WAN")
    chain = []
    while key in by_id:
        attr = by_id.pop(key)
        chain.append(".".join(key))
        dep, = attr["depends"]
        key = (dep["version"], dep["field"])
    return chain + [".".join(key)]


def run(work, output):
    def cli(*args):
        cmd = [sys.executable, str(HOME / "start.py"), "--workspace", str(work), *args]
        return json.loads(subprocess.check_output(cmd))

    results = {}
    checks = {}
    def check(label, ok):
        checks[label] = bool(ok)

    project = cli("project")
    common = [m for m in project["macros"] if m["path"].startswith("common/macros/")]
    check("四个独立 Campaign", {c["name"] for c in project["campaigns"]} == set(CASES))
    check("公共库只注册一次", len(common) == len(set(x["name"] for x in common)) == 14)
    check("文件解码", not project["warnings"])
    macro = cli("macro", "--id", next(m["id"] for m in common if m["name"] == "eligible"))
    check("公共片段和嵌套宏", macro["type"] == "片段" and macro["nested"] == ["adult"])
    check("共用配置及宏脚本行数", all(len(p.read_text(encoding="utf8").splitlines()) > 60
                              for p in (work/"source/common").rglob("*.sas")))
    for idx, (c, (table, raw, func, expected, origin, count)) in enumerate(CASES.items(), 1):
        global_checks = checks
        checks = {}
        x = cli("inspect", "--campaign", c)
        d, r, report = x["draft"], x["result"], x["report"]
        files = x["files"]
        order = d["order"]
        sizes = [len((work/"source"/f["path"]).read_text(encoding="utf8").splitlines()) for f in files]
        check("文件数及隔离", len(files) == count and all(f["path"].startswith("campaigns/"+c+"/") for f in files))
        check("每个脚本超过 60 行", min(sizes)>60)
        check("12 个脚本按序选中", [Path(k).name[:2] for k in order] == [f"{j:02}" for j in range(12)])
        check("无跨目录资源", all(k.startswith(("common/", "campaigns/"+c+"/")) for k in x["resources"]))
        check("公共引用及嵌套 Include", len(r["includes"])==4 and all(i["resolved"] for i in r["includes"]))
        check("宏按需选择", not any(m["name"] == "unused_legacy" for m in r["profiles"]))
        suppress = next(m for m in r["invocations"] if m["name"] == "suppress")
        check("宏实际输入和输出", set(suppress["inputs"])=={"WRK.BASE","CRM.EXCLUSION"} and suppress["outputs"]==["WRK.CLEAN"])
        check("无循环且依赖与执行顺序一致", all(e["src"] < e["dst"] for e in r["edges"]))
        check("无阻断性错误", not any(i["block"] for i in r["issues"]))
        edges = {(e["src"], e["dst"]) for e in r["edges"] if e["kind"]=="ORDER"}
        check("Precount → QC → 渠道", {(6,7),(7,8),(7,9),(7,10),(7,11)} <= edges)
        check("先生成 WORK 再引用", not any(i["source_type"]=="MISSING" for i in r["inputs"]))
        check("上批名单停在外部输入", any(i["table"]=="WRK.LAST_TARGET_202610" and i["lineage_boundary"] for i in r["inputs"]))
        check("同名月变量分时绑定", [v["value"] for v in r["variables"] if v["name"]=="month"]==["202611","202610"])
        floor = next(v for v in r["variables"] if v["name"]=="floor_amt")
        check("日志、缺失及冲突", (floor["value"],floor["source"])==(expected,origin))
        check("四处跨文件引用", set(floor["nodes"])=={2,4,5,7})
        check("原始宏及其所在行注释", any("&floor_amt." in l and "floor_amt="+(expected or "UNRESOLVED") in l for l in r["standardized"].splitlines()))
        check("业务注释保留", "主属性 metric_wan" in r["standardized"])
        check("标准化行映射完整", [m["standardized_line"] for m in r["mapping"]] == list(range(1,len(r["standardized"].splitlines())+1)))
        check("动态逻辑留待复核", any("动态宏需复核 %report_counts" in i["message"] for i in r["issues"]))
        check("运行时变量不猜值", {"target_count","qc_errors"} <= {v["name"] for v in r["variables"] if v["value"] is None})
        path = field_path(x)
        base = ["WRK.BASE@2.METRIC_WAN"] if idx==1 else []
        check("金额完整值链", path == ["WRK.CLEAN@1.METRIC_WAN"]+base+["WRK.BASE@1.METRIC_WAN","WORK.JOINED@1.METRIC","WORK.MEASURE@1.METRIC",f"ODS.{table}@0.{raw.upper()}"])
        attr = next(a for a in report["attributes"] if a["table"]=="WORK.MEASURE" and a["field"]=="METRIC")
        check("聚合表达式", attr["expression"]==f"{func}({raw})")
        check("分组及聚合过滤", {t["kind"] for t in attr["conditions"]} >= {"GROUP BY","HAVING","WHERE"})
        check("万元换算", any(a["version"]=="WRK.BASE@1" and a["field"]=="METRIC_WAN" and a["expression"]=="metric / 10000" for a in report["attributes"]))
        for suffix in ("_sms.txt","_email.xlsx"):
            check("接口字段 "+suffix,{a["field"] for a in report["attributes"] if a["table"].endswith(suffix)}==CHANNEL_FIELDS)
        check("原生 SAS 表输出", "WRK.LAST_TARGET_202611" in r["nodes"][10]["outputs"])
        a = Agent(work)
        try:
            draft = deepcopy(d)
            draft["manual"][floor["id"]]="76543"
            changed = a.inspect(c, draft)
            check("改值联动代码和血缘", "metric >= 76543" in changed["result"]["standardized"] and
                  any("76543" in f["expression"] for t in changed["report"]["attributes"] for f in t["conditions"]))
            bad = deepcopy(d)
            bad["order"][6:8] = reversed(bad["order"][6:8])
            check("拦截错误质检顺序", any(i["block"] and "顺序冲突" in i["message"] for i in a.inspect(c,bad)["result"]["issues"]))
            bad = deepcopy(d)
            bad["order"].pop(2)
            check("拦截缺失的 WORK 生产者",any(i["block"] and "WORK.MEASURE" in i["message"] for i in a.inspect(c,bad)["result"]["issues"]))
            if idx==1:
                check("成功优先、失败隔离、旧版及完全副本排除", order[2].endswith("/02_Measure.sas") and d["run"]=="2026-11-30" and not any("xxx" in k or "Duplicate" in k for k in order))
                check("Hash 表与伪表排查","REF.RATES" in r["nodes"][3]["inputs"] and "WORK.SET" not in r["nodes"][3]["outputs"])
                draft["order"][2]=order[2].replace(".sas","_v2.sas")
                swap = a.inspect(c,draft)
                check("替换版本重算", field_path(swap)[-1]=="HIST.TERM_CONTRACT@0.PRINCIPAL" and "from hist.term_contract" in swap["result"]["standardized"])
            elif idx==2:
                check("整批快照", d["snapshot"]=="202611" and all("/202611/" in k for k in order))
                oct_x = a.inspect(c,a.recommend(c,"202610"))
                check("回到十月无串批", oct_x["draft"]["run"]=="2026-10-31" and "ODS.CUSTOMER_202610" in oct_x["result"]["nodes"][1]["inputs"] and "ODS.CUSTOMER_202611" not in str(oct_x["result"]["inputs"]))
                check("MERGE 两端", {"WORK.PIVOT","WORK.PRIOR_EVENTS"}<=set(r["nodes"][3]["inputs"]))
            elif idx==3:
                check("无日志选修改时间最近的 Base", not x["runs"] and order[4].endswith("04_Base.sas"))
                check("动态透传不猜测", any("动态宏需复核 %pull_remote" in i["message"] for i in r["issues"]) and "WORK.REMOTE_CHECK" not in r["nodes"][3]["outputs"])
            else:
                check("文件回读顺序",{8,9} <= {e["src"] for e in r["edges"] if e["dst"]==11 and e["kind"]=="DATA"})
                check("特殊字段及 DATALINES4", "'Message Key'n=strip(send_key);" in r["standardized"] and "SMS Text" in r["standardized"])
                check("动态执行提示",any("CALL EXECUTE" in i["message"] for i in r["issues"]))
            check("未写入草稿或审批", a.inspect(c)["draft"]==d and not a.p.history() and not x["versions"])
        finally:
            a.close()
        dest=output/c
        dest.mkdir(parents=True,exist_ok=True)
        check("每批输出目录独立", all("/"+c.split("/")[1]+"/" in k for n in r["nodes"] for k in n["outputs"] if k.startswith("FILE:")))
        (dest/"draft.sas").write_text(r["standardized"],encoding="utf8")
        summary = dict(files=len(files),minimum=min(sizes),lines=sum(sizes),nodes=len(order),edges=len(r["edges"]),
                       steps=len(r["steps"]),candidates=len(report["attributes"]),floor=expected,source=origin,
                       chain=path,issues=[i["message"] for i in r["issues"]],warnings=report["warnings"],checks=checks)
        results[c]=summary
        for name,data in [("dag",dict(nodes=r["nodes"],edges=r["edges"])),("lineage",report),
                          ("steps",r["steps"]),("source_map",r["mapping"]),("review",dict(issues=r["issues"],draft=d,variables=r["variables"]))]:
            (dest/(name+".json")).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
        checks=global_checks
    result=dict(project=checks,campaigns=results)
    (output/"results.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    return result

def main():
    dest=HOME/"advanced_results"
    manifest=json.loads((HOME/"advanced_files.json").read_text(encoding="utf8"))
    with tempfile.TemporaryDirectory(prefix="CaK-lab-") as tmp:
        work=Path(tmp)
        for rel, info in manifest.items():
            p=HOME/"advanced"/rel
            if not p.resolve().is_relative_to((HOME/"advanced").resolve()) or hashlib.sha256(p.read_bytes()).hexdigest()!=info["sha256"]:
                raise ValueError("Changed fixture: "+rel)
            dst=work/rel
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(p,dst)
            import os
            os.utime(dst,(info["stamp"],info["stamp"]))
        result=run(work,dest)
    groups={"Project":result["project"], **{k:v["checks"] for k,v in result["campaigns"].items()}}
    failed=0
    for name, checks in groups.items():
        bad=[k for k,v in checks.items() if not v]
        failed+=len(bad)
        print(name,len(checks)-len(bad),"/",len(checks),*bad)
    print(dest)
    return int(bool(failed))

if __name__=="__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
