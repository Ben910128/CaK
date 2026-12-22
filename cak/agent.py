"""One local workflow. Only the interactive server receives review operations."""

from .metadata import review as schema_review
from .analyze import analyze
from .baseline import package, read, validate, verify
from .lineage import lineage
from .project import Project, decode, digest, now
from .sas import hidden, registry


class Agent:
    def __init__(self, root):
        self.p = Project(root)
        self.reg = registry(self.p)
        self.revision = self.p.get("revision", 0)
        self.ticket = digest([self.p.scanid, self.revision])

    def close(self):
        self.p.db.close()

    def list(self):
        p = self.p
        known = {
            row[0].split("/", 1)[1]
            for row in p.db.execute("select k from kv where k like 'versions/%'")
        }
        return dict(
            ticket=self.ticket,
            root=str(p.root),
            warnings=p.warnings,
            history=p.history(),
            skipped=p.skipped,
            sharedSkipped=p.shared_skipped,
            campaigns=[
                dict(
                    name=c,
                    count=sum(
                        k.startswith("campaigns/" + c + "/") and k.lower().endswith(".sas")
                        for k in p.files
                    ),
                    logs=sum(
                        k.startswith(("logs/" + p.cfg["logs"].get(c, c).strip("/") + "/", "campaigns/" + c + "/"))
                        for k in p.logs
                    ),
                    draft=p.get("draft/" + c) is not None,
                    versions=p.get("versions/" + c, []),
                )
                for c in sorted(known | set(p.campaigns))
            ],
            macros=[
                {
                    k: m[k]
                    for k in [
                        "name",
                        "path",
                        "id",
                        "line",
                        "type",
                        "dynamic",
                        "inputs",
                        "outputs",
                        "review",
                        "nested",
                        "proposal",
                    ]
                }
                for m in self.reg.values()
            ],
        )

    def draft(self, c):
        d = self.p.get("draft/" + c)
        if (
            d
            and all(path in self.p.files for path in d["order"])
            and (not d["run"] or any(l["run"] == d["run"] for l in self.p.inventory(c)[1]))
        ):
            return d
        return self.recommend(c)

    def recommend(self, c, snapshot=None, run=None):
        # Preserve initial order except for known constraints and unambiguous WORK producers.
        import heapq

        d = self.p.recommend(c, snapshot, run)
        r = analyze(self.p, self.reg, c, d)
        deps = {(e["src"], e["dst"]) for e in r["edges"]}
        for external in r["inputs"]:
            if external["source_type"] != "MISSING":
                continue
            candidates = [n["id"] for n in r["nodes"] if external["table"] in n["outputs"]]
            if len(candidates) == 1 and candidates[0] != external["node"]:
                deps.add((candidates[0], external["node"]))
        counts = [0] * len(d["order"])
        after = [[] for _ in counts]
        for a, b in deps:
            counts[b] += 1
            after[a].append(b)
        queue = [i for i, k in enumerate(counts) if not k]
        result = []
        while queue:
            n = heapq.heappop(queue)
            result.append(d["order"][n])
            for k in after[n]:
                counts[k] -= 1
                if counts[k] == 0:
                    heapq.heappush(queue, k)
        if len(result) == len(counts):
            d["order"] = result
        return d

    def inspect(self, c, draft=None):
        p = self.p
        d = draft if draft is not None else self.draft(c)
        validate(p, c, d)
        files, logs = p.inventory(c)
        res = analyze(p, self.reg, c, d)
        # Lineage annotates step dictionaries. Keep the publication digest tied
        # to the unmodified analysis, including projects without Base metadata.
        report = lineage([step.copy() for step in res["steps"]], p.meta, c)
        for f in files:
            f["logs"] = [{k: v for k, v in l.items() if k != "evidence"} for l in f["logs"]]
            f["reason"] = (
                "最近成功"
                if any(l["status"] == "SUCCESS" for l in f["logs"])
                else "按修改时间"
                if not f["logs"]
                else "日志待核对"
            )
            if any(l["status"] == "SUCCESS" and l["stamp"] < f["stamp"] for l in f["logs"]):
                f["reason"] = "运行后修改"
        return dict(
            ticket=self.ticket,
            files=files,
            runs=sorted({x["run"] for x in logs}, reverse=True),
            draft=d,
            preview=digest(res),
            report=report,
            versions=p.get("versions/" + c, []),
            resources=[k for k in p.files if k.startswith(p.shared + ("campaigns/" + c + "/",))],
            result=res,
            schema=schema_review(p,c,res,report),
        )

    def query(self, x):
        c = x.get("campaign", "")
        action = x["action"]
        p = self.p
        if action == "delivery":
            from .delivery import TITLES, generate

            kind = x.get("kind")
            if kind not in TITLES or x.get("ticket") != self.ticket or not x.get("snapshot"):
                raise ValueError("交付范围或项目版本已变化，请重新扫描")
            return generate(self, x, (kind,))[kind]
        if action == "discover":
            from .knowledge import snapshot

            return snapshot(self, x)
        if action == "project":
            return self.list()
        if action == "macro":
            return self.reg[x["id"]]
        if action == "recommend":
            return self.recommend(c, x.get("snapshot"), x.get("run"))
        if action == "inspect":
            return self.inspect(c, x.get("draft"))
        if action == "source":
            path = x["path"]
            if path in p.files:
                return hidden(p.files[path]["text"])
            if path in p.logs:
                return hidden(decode((p.root / "source" / path).read_bytes(), p.cfg["encoding"]))
            raise ValueError("找不到该资源")
        if action == "baseline":
            return read(p, c, x["version"], x.get("table"), x.get("field"), x.get("step"))
        if action == "verify":
            return verify(p, c, x["version"])[1]
        raise ValueError("未知操作")

    def review(self, x):
        p = self.p
        if x.get("ticket") != self.ticket:
            raise ValueError("文件或审批记录已变化，请刷新后重审")
        action = x["action"]
        c = x.get("campaign", "")
        actor = x.get("actor", "").strip()
        if not actor or len(actor) > 80:
            raise ValueError("请填写审核人")
        p.db.execute("BEGIN IMMEDIATE")
        if self.revision != p.get("revision", 0):
            raise ValueError("草稿过期")
        if action == "submit":
            from .delivery import submit

            submit(self, x, actor)
        elif action in ("knowledge", "reference"):
            from .knowledge import record

            record(self, x, actor)
        elif action == "approveMacro":
            m = self.reg[x["id"]]
            note = x["note"].strip()
            if not note:
                raise ValueError("请提供审核说明")
            record = dict(
                actor=actor,
                time=now(),
                note=note,
                version=(m["review"] or {}).get("version", 0) + 1,
                signature=m["signature"],
                id=m["id"],
            )
            p.put("approval/" + m["signature"], record)
            p.audit(actor, action, m["name"], record)
        else:
            d = x["draft"]
            validate(p, c, d)
            versions = p.get("versions/" + c, [])
            prev = p.get("draft/" + c)
            details = dict(
                time=now(),
                actor=actor,
                action=action,
                changes={k: v for k, v in d.items() if not prev or prev.get(k) != v},
            )
            history = p.get("edits/" + c, []) + [details]
            if action == "save":
                p.put("draft/" + c, d)
                p.put("edits/" + c, history)
            elif action == "publish":
                a = analyze(p, self.reg, c, d)
                if x.get("preview") != digest(a):
                    raise ValueError("分析结果已变化，请重新核对")
                m = package(p, c, d, a, actor, versions[-1]["id"] if versions else None, history)
                bid = m["baseline_id"]
                versions.append(
                    dict(id=bid, time=m["created"], actor=actor, coverage=m["coverage"])
                )
                p.put("published/" + c + "/" + bid, digest(m))
                p.put("versions/" + c, versions)
                p.put("draft/" + c, None)
                p.put("edits/" + c, [])
                details["version"] = bid
            else:
                raise ValueError("无效审核动作")
            p.audit(actor, action, c, details)
        p.put("revision", self.revision + 1)
        p.db.commit()
        return dict(ok=True, version=versions[-1]["id"] if action == "publish" else None)
