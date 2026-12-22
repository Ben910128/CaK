"""Evaluate selected static SAS events within one review session."""

import re
from pathlib import PurePosixPath

from .project import digest
from .paths import resolve as resolve_resource
from .sas import SECRET, VAR, calls, comment_type, events, hidden, mask, table_events


def unique(xs):
    return list(dict.fromkeys(xs))


def norm(x):
    return x.upper() if "." in x else "WORK." + x.upper()


def safe(x):
    return (
        hidden(str(x))
        .replace("*/", "* /")
        .replace("/*", "/ *")
        .replace("\n", " ")
        .replace("\r", " ")
    )


class Session:
    def __init__(self, project, profiles, c, draft, logs=None):
        self.p = project
        self.profiles = profiles
        self.c = c
        self.d = draft
        self.nodes = []
        self.edges = []
        self.issues = []
        self.inputs = []
        self.steps = []
        self.variables = {}
        self.current = {}
        self.bindings = {}
        self.invocations = []
        self.refs = []
        self.includes = []
        self.comments = []
        self.map = []
        self.lines = []
        self.libs = {}
        self.library = {}
        self.resources = set()
        self.used = set()
        self.stack = []
        self.versions = {}
        self.readers = {}
        self.logs = logs or {}
        self.found = {}
        self.filelogs = {}
        self.defs = {}
        for x in profiles.values():
            self.defs.setdefault(x["path"], {})[x["start"]] = x
        files, rawlogs = project.inventory(c)
        for f in files:
            match = [l for l in f["logs"] if l["run"] == draft["run"] and l["status"] != "FAILED"]
            self.filelogs[f["path"]] = match
        self.n = 0
        self.path = ""
        self.line = 0
        self.pending = None
        self.unknowns = []
        self.expansions = 0

    def issue(self, msg, block=False, key=None):
        item = dict(message=msg, node=self.n, path=self.path, line=self.line, block=block)
        item["id"] = key or digest(item)[:16]
        if not any(q["id"] == item["id"] for q in self.issues):
            self.issues.append(item)

    def edge(self, a, b, kind, label):
        if a is None or a == b:
            return
        e = dict(src=a, dst=b, kind=kind, label=label)
        if e not in self.edges:
            self.edges.append(e)

    def emit(self, text, note="", source=None):
        if not text:
            return
        path, line = source or (self.path, self.line)
        rows = text.splitlines() or [""]
        for j, row in enumerate(rows):
            if j == len(rows) - 1 and note:
                row += "  /* " + safe(note) + " */"
            self.lines.append(row)
            self.map.append(
                dict(
                    standardized_line=len(self.lines),
                    path=path,
                    line=line + j,
                    node=self.n,
                    chain=list(self.stack),
                    rev=self.p.files[path]["rev"],
                )
            )

    def define(self, k, value=None, expr=None, origin="入口", runtime=False):
        k = k.lower()
        loc = (
            [
                self.path,
                self.p.files[self.path]["rev"],
                self.line,
                self.stack,
                self.nodes[self.n]["path"],
                self.d["order"][: self.n].count(self.nodes[self.n]["path"]),
                self.pos,
            ]
            if expr is not None
            else ["entry"]
        )
        key = k + "-" + digest([self.c, self.d["run"], loc])[:16]
        logs = self.logs.get(key, [])
        vals = unique(l["value"] for l in logs)
        manual = self.d["manual"].get(key)
        secret = bool(SECRET.search(k))
        conflict = len(vals) > 1 or (value is not None and any(x != value for x in vals))
        if manual is not None:
            value = manual
            origin = "人工"
        elif conflict:
            value = None
            origin = "冲突"
        elif value is None and len(vals) == 1:
            value = vals[0]
            origin = "Log"
        if secret:
            value = None
            logs = []
            origin = "敏感值"
        v = dict(
            id=key,
            name=k,
            value=value,
            source=origin,
            expression=None if secret else expr,
            logs=logs,
            path=self.path if expr is not None else None,
            line=self.line if expr is not None else None,
            node=self.n if expr is not None else None,
            nodes=[],
            parents=[],
            conflict=conflict,
            runtime=runtime,
        )
        self.current[k] = v
        self.variables[key] = v
        return v

    def resolve(self, s, local=None, annotate=True):
        local = local or {}
        notes = []
        refs = []
        out = []
        last = 0
        for m in VAR.finditer(mask(s)[1]):
            k = m[1].lower()
            if k in local:
                val = local[k]
            else:
                v = self.current.get(k) or self.define(k)
                key = v["id"]
                val = v["value"]
                if self.n not in v["nodes"]:
                    v["nodes"].append(self.n)
                self.edge(v["node"], self.n, "PARAM", "&" + k)
                if not SECRET.search(k):
                    for log in self.filelogs.get(self.nodes[self.n]["path"], []):
                        for r in log["evidence"]:
                            if r["name"] == k and r not in self.found.setdefault(key, []):
                                self.found[key].append(r)
                ref = dict(
                    binding=key,
                    path=self.path,
                    line=self.line + s.count("\n", 0, m.start()),
                    column=m.start()
                    - s.rfind("\n", 0, m.start())
                    + (self.col if "\n" not in s[: m.start()] else 0),
                    original=m[0],
                    node=self.n,
                    value=val,
                    chain=list(self.stack),
                    standardized_line=len(self.lines) + 1 + s.count("\n", 0, m.start())
                    if annotate
                    else None,
                )
                ref["source_rev"] = self.p.files[self.path]["rev"]
                self.refs.append(ref)
                refs.append(ref)
            out.append(s[last : m.start()])
            out.append(val if val is not None else m[0])
            last = m.end()
            notes.append(k + "=" + (val if val is not None else "UNRESOLVED"))
        out.append(s[last:])
        return "".join(out), unique(notes)

    def resource(self, target):
        key = target.strip().replace("\\", "/")
        lookup = key.casefold()
        choices = []
        if lookup in self.d["resources"]:
            choices = [self.d["resources"][lookup]]
        else:
            mapped = resolve_resource(self.p.cfg["paths"],key)
            if mapped:
                choices = [mapped]
            if not choices:
                choices = [
                    str(PurePosixPath(self.path).parent / key),
                    "campaigns/" + self.c + "/" + key,
                    "includes/" + key,
                    "macros/" + key,
                    "common/libname/" + key,
                    "common/macros/" + key,
                ]
        allowed = ("campaigns/" + self.c + "/",) + self.p.shared
        for t in choices:
            cand = [
                x for x in self.p.files if x.startswith(allowed) and x.casefold() == t.casefold()
            ]
            if len(cand) == 1:
                return cand[0]
        if "&" not in key:
            cand = [
                x
                for x in self.p.files
                if x.startswith(allowed) and x.split("/")[-1].casefold() == lookup.split("/")[-1]
            ]
            if cand:
                self.issue("路径需绑定 " + key + "，候选 " + "、".join(cand[:4]))
        return None

    def macro(self, name, args, depth):
        d = self.library.get(name)
        if not d:
            eligible = [
                x
                for x in self.profiles.values()
                if x["name"] == name
                and any(x["path"].startswith(s) for s in self.p.cfg["macro_search"])
            ]
            mapped = [item for item in eligible if item["path"].startswith(self.p.mapped_roots)]
            if len(mapped) == 1:
                d = mapped[0]
            elif len(eligible) == 1:
                d = eligible[0]
        inv = dict(
            id="I" + str(len(self.invocations) + 1),
            name=name,
            args=args,
            path=self.path,
            line=self.line,
            node=self.n,
            definition=d["id"] if d else None,
            inputs=[],
            outputs=[],
            chain=list(self.stack),
        )
        self.invocations.append(inv)
        if not d or d["id"] in self.stack or depth > 18 or len(self.invocations) > 5000:
            self.issue("宏未定位、递归或过深 %" + name)
            return None, "%" + name + " UNRESOLVED"
        self.used.add(d["id"])
        self.resources.add(d["path"])
        self.edge(self.bindings.get(name), self.n, "MACRO", "%" + name)
        local = {k: (v if v else None) for k, v in d["params"]}
        for j, x in enumerate(args):
            k, eq, v = x.partition("=")
            if eq and k.strip().lower() in local:
                local[k.strip().lower()] = v.strip()
            elif j < len(d["params"]):
                local[d["params"][j][0]] = x
        inv["params"] = local.copy()
        for dec in re.finditer(r"(?i)%local\s+([^;]+)", mask(d["body"])[0]):
            for key in dec[1].split():
                local[key.lower()] = None
        if d["dynamic"]:
            self.issue("动态宏需复核 %" + name)
            for key in d["sets"]:
                self.define(key, None, "调用 %" + name, "动态宏", True)
            return None, "%" + name + " · DYNAMIC"
        if not d.get("review") and not d["path"].startswith("campaigns/"):
            self.issue("公共宏尚未复核 %" + name)
        prev = self.path, self.line, self.col, self.pos
        self.path = d["path"]
        self.line = d["body_line"]
        self.col = 0
        self.pos = d["start"]
        self.stack.extend([inv["id"], d["id"]])
        before = len(self.steps)
        if d["type"] == "片段":
            val, notes = self.resolve(d["body"], local, False)
            val, extra = self.expand(val, depth + 1)
            val = val.strip()
            if any(x in val for x in ["&", "%"]) or not val:
                self.issue("宏表达式待解析 %" + name)
                val = None
            inv["expression"] = val
            note = "=> " + (val or "UNRESOLVED")
        else:
            self.flush()
            before = len(self.steps)
            self.walk(d["body"], local, False, depth + 1)
            self.flush()
            for key in ("inputs", "outputs"):
                inv[key] = unique(t for st in self.steps[before:] for t in st[key])
            note = (
                "%"
                + name
                + " ["
                + d["id"][:8]
                + "] "
                + ", ".join(inv["inputs"])
                + " => "
                + ", ".join(inv["outputs"])
            )
            if d.get("review"):
                note += " | " + d["review"]["note"]
            elif d["blocks"]:
                note += (
                    " | "
                    + " ".join(
                        b["text"]
                        for b in d["blocks"]
                        if re.match(r"(?i)(where|if|and|having)\b", b["text"])
                    )[:240]
                )
            params = ", ".join(
                k + "=" + str(self.current[k]["value"]) for k in d["variables"] if k in self.current
            )
            if params:
                note += " | " + params
            val = ""
        self.stack[-2:] = []
        self.path, self.line, self.col, self.pos = prev
        return val, note

    def expand(self, s, depth):
        last = 0
        result = []
        notes = []
        for name, args, i, j in calls(s):
            if i < last:
                continue
            start_line = self.line
            self.line += s.count("\n", 0, i)
            v, note = self.macro(name, args, depth)
            self.line = start_line
            result.extend([s[last:i], s[i:j] if v is None else v])
            last = j
            notes.append(note)
        return "".join(result) + s[last:], notes

    def annotated(self, raw, notes, refs):
        # Place each binding next to the physical source line, not the SQL terminator.
        rows = raw.splitlines()
        per_line = {}
        for r in refs:
            if r["path"] != self.path or r["standardized_line"] is None:
                continue
            j = r["line"] - self.line
            v = self.variables[r["binding"]]
            entry = v["name"] + "=" + (v["value"] if v["value"] is not None else "UNRESOLVED")
            if entry in notes:
                per_line.setdefault(j, []).append(entry)
        for note in notes:
            if any(note in values for values in per_line.values()):
                continue
            j = len(rows) - 1
            if note.startswith("=> "):
                target = next(
                    (k for k, t in enumerate(rows) if "%" in t and "%let" not in t.lower()), None
                )
                if target is None:
                    target = next((k for k, t in enumerate(rows) if "&" in t), None)
                if target is not None:
                    j = target
            per_line.setdefault(j, []).append(note)
        _, _, spans = mask(raw)
        for j, vals in per_line.items():
            if not 0 <= j < len(rows):
                continue
            pos = sum(len(x) + 1 for x in rows[:j]) + len(rows[j])
            if any(i < pos < b for i, b, _ in spans):
                continue
            rows[j] += "  /* " + safe(" | ".join(unique(vals))) + " */"
        self.emit("\n".join(rows))

    def walk(self, s, local=None, render=True, depth=0):
        self.expansions += 1
        if self.expansions > 4000:
            raise ValueError("展开数量超过上限，请核对重复引用")
        path = self.path
        offset = self.line
        code, visible, spans = mask(s)
        for i, j, kind in spans:
            if kind == "comment":
                self.comments.append(
                    dict(
                        path=path,
                        line=offset + s.count("\n", 0, i),
                        kind=comment_type(s[i:j]),
                        text=hidden(s[i:j]),
                    )
                )
            if kind == "unclosed":
                self.issue("未闭合的注释或数据段", True)
        skip = 0
        last = 0
        guard = 0

        def gap(a, b):
            if not render or not s[a:b].strip():
                return
            text = s[a:b]
            if any(
                a <= i
                and j <= b
                and typ == "comment"
                and comment_type(s[i:j]) in ("decoration", "disabled_code")
                for i, j, typ in spans
            ):
                for i, j, typ in reversed(spans):
                    if (
                        a <= i
                        and j <= b
                        and typ == "comment"
                        and comment_type(s[i:j]) in ("decoration", "disabled_code")
                    ):
                        text = text[: i - a] + "\n" * s[i:j].count("\n") + text[j - a :]
                if not text.strip():
                    return
            self.emit(text, source=(path, offset + s.count("\n", 0, a)))

        for i, j, raw in events(s):
            if i < skip:
                continue
            self.path = path
            self.line = offset + s.count("\n", 0, i)
            self.pos = i
            self.col = i - s.rfind("\n", 0, i) - 1
            gap(last, i)
            last = j
            d = self.defs.get(path, {}).get(i) if render else None
            if d:
                if not guard:
                    self.library[d["name"]] = d
                    self.bindings[d["name"]] = self.n
                skip = last = d["end"]
                if render and path.startswith("campaigns/"):
                    self.emit("/* Macro " + d["name"] + " · " + d["id"] + " */")
                continue
            if re.match(r"(?i)\s*%(?:if|else|do|macro)\b", raw) or guard:
                self.issue("动态控制流待复核")
                for key in re.findall(r"(?i)%let\s+(\w+)", raw):
                    self.define(key, None, raw, "动态分支", True)
                guard = max(
                    0,
                    guard
                    + len(re.findall(r"(?i)%do\b", raw))
                    - len(re.findall(r"(?i)%end\b", raw)),
                )
                if render:
                    self.emit(raw)
                continue
            if local is not None and re.match(r"(?i)%local\b", raw):
                continue
            ref_start = len(self.refs)
            value, notes = self.resolve(raw, local, render)
            inc = re.match(r"(?is)%inc(?:lude)?\s+(.+?)\s*;?$", value)
            if inc:
                for r in self.refs[ref_start:]:
                    if r["path"] == path:
                        r["standardized_line"] = len(self.lines) + 1
                parts = re.findall(r"""'([^']+)'|"([^"]+)"|(\w+)""", inc[1].split(" / ")[0])
                if not parts:
                    self.issue("Include 表达式不明")
                    if render:
                        self.emit(raw, "UNRESOLVED")
                for a, b, ref in parts:
                    target = a or b or self.libs.get("FILE:" + ref.upper(), (ref, None))[0]
                    dest = self.resource(target)
                    ir = dict(
                        id="R" + str(len(self.includes) + 1),
                        path=path,
                        line=self.line,
                        target=target,
                        resolved=dest,
                        node=self.n,
                        chain=list(self.stack),
                    )
                    self.includes.append(ir)
                    if not dest or dest in self.stack or depth >= 24:
                        self.issue("Include 缺失或循环 " + target)
                        if render:
                            self.emit(raw, "UNRESOLVED")
                        continue
                    self.resources.add(dest)
                    if render:
                        self.emit("/* BEGIN INCLUDE " + safe(dest) + " */")
                    loc = self.line, self.pos, self.col
                    self.stack.extend([ir["id"], dest])
                    self.path = dest
                    self.line = 1
                    self.walk(self.p.files[dest]["text"], local, True, depth + 1)
                    self.stack[-2:] = []
                    self.path = path
                    self.line, self.pos, self.col = loc
                    if render:
                        self.emit("/* END INCLUDE " + safe(dest) + " */")
                continue
            let = re.match(r"(?is)%let\s+(\w+)\s*=\s*(.*?)\s*;\s*$", value)
            if let:
                k = let[1].lower()
                v = let[2]
                if re.search(r"&|%\w", v):
                    v = None
                if local is not None and (
                    k in local
                    or (
                        k not in self.current
                        and not re.search(r"(?i)%global\s+[^;]*\b" + re.escape(k) + r"\b", code)
                    )
                ):
                    local[k] = v
                else:
                    assigned = self.define(k, v, raw, "推导" if notes else "%let")
                    if assigned["source"] == "推导":
                        assigned["parents"] = unique(r["binding"] for r in self.refs[ref_start:])
            else:
                value, extra = self.expand(value, depth)
                notes += extra
                for m in re.finditer(
                    r"""(?i)(?:into\s*:|call\s+symputx?\s*\(\s*['"])(\w+)""", value
                ):
                    self.define(m[1], None, raw, "运行时", True)
                lib = re.match(r"""(?i)(libname|filename)\s+(\w+)\s+['"]([^'"]+)""", value)
                if lib:
                    self.libs[
                        ("FILE:" if lib[1].lower() == "filename" else "") + lib[2].upper()
                    ] = (lib[3], self.n)
                elif clear := re.match(r"(?i)filename\s+(\w+)\s+clear\s*;", value):
                    self.libs.pop("FILE:" + clear[1].upper(), None)
                elif value.strip(" \n;"):
                    self.statement(raw, value)
                if notes:
                    for op, t in table_events(value):
                        if t.lower() not in raw.lower():
                            notes.append("=> " + t)
            if render:
                safe_line = not any(
                    a < j < b or (a < j and i < b and typ in ("literal", "data"))
                    for a, b, typ in spans
                )
                self.annotated(raw, notes if safe_line else [], self.refs[ref_start:])
        gap(last, len(s))

    def statement(self, raw, s):
        first = s.strip().lower()
        if re.match(r"^(proc|data|create|insert|update|delete\s+from|drop\s+table)\b", first):
            self.flush()
        if self.pending is None:
            self.pending = dict(
                id="S" + str(len(self.steps) + 1),
                node=self.n,
                path=self.path,
                line=self.line,
                chain=list(self.stack),
                original="",
                resolved="",
                inputs=[],
                outputs=[],
                reads=[],
                writes=[],
                lib={},
            )
        st = self.pending
        st["original"] += raw + "\n"
        st["resolved"] += s + "\n"
        st["lib"] = {k: v[0] for k, v in self.libs.items()}
        if re.match(r"^(run|quit)\b", first) or re.match(
            r"^(create|insert|update|delete\s+from|drop\s+table)\b", first
        ):
            self.flush()

    def flush(self):
        st = self.pending
        if not st:
            return
        self.pending = None
        sql = st["resolved"]
        node = self.nodes[st["node"]]
        ev = list(table_events(sql))
        code = mask(sql)[0]
        for ref in re.finditer(r"(?im)(?:^|;)\s*(infile|file)\s+(\w+)", sql):
            key = "FILE:" + ref[2].upper()
            if key in self.libs:
                name, owner = self.libs[key]
                self.edge(owner, st["node"], "ENV", key)
                ev.append(("read" if ref[1].lower() == "infile" else "write", "FILE:" + name))
        for hit in re.finditer(r"(?i)\bhash\s+\w+\s*\([^;]*?\bdataset\s*:", code):
            ref = re.match(r"""\s*['"]([\w.]+)""", sql[hit.end():])
            if ref:
                ev.append(("read", ref[1].upper()))
            self.issue("Hash 查找与字段映射需复核")
        if re.search(r"(?i)\bcall\s+execute\s*\(", code):
            self.issue("CALL EXECUTE 在运行时生成代码，需复核")
        if re.search(r"(?i)\bproc\s+(?:fcmp|iml|ds2|datasets)\b", code):
            self.issue("专用过程内的依赖需复核")
        for hit in re.finditer(r"(?i)\bods\s+(?:excel|pdf|rtf)\s+file\s*=", code):
            ref = re.match(r"""\s*['"]([^'"]+)""", sql[hit.end():])
            if ref:
                ev.append(("write", "FILE:" + ref[1]))
            self.issue("ODS 输出需按报表步骤核对字段")

        if re.search(r"(?i)proc\s+sort\b", sql) and ev and not any(t == "write" for t, _ in ev):
            ev.append(("write", ev[0][1]))
        for m in re.finditer(r"""(?im)\b(?:outfile\s*=|file\s+)\s*['"]([^'"]+)""", sql):
            ev.append(("write", "FILE:" + m[1]))
        for m in re.finditer(r"""(?im)\b(?:datafile\s*=|infile\s+)\s*['"]([^'"]+)""", sql):
            ev.append(("read", "FILE:" + m[1]))
        if not ev:
            if re.search(
                r"(?i)\b(?:connect\s+to|execute\s*\(|proc\s+datasets|call\s+execute)", sql
            ):
                self.issue("未覆盖的动态或过程语句")
            return
        self.steps.append(st)
        for op, raw in sorted(unique(ev), key=lambda e: e[0] != "read"):
            table = raw if raw.startswith("FILE:") else norm(raw)
            if "&" in table:
                self.issue("对象名未解析 " + table)
            lib, _, member = table.partition(".")
            physical = (
                st["lib"].get(lib, lib) + "/" + member if not table.startswith("FILE:") else table
            )
            if lib in self.libs:
                self.edge(self.libs[lib][1], st["node"], "ENV", lib)
            old = self.versions.get(physical)
            version = old[0] if old else 0
            if op == "read":
                obj = table + "@" + str(version)
                if old:
                    if old[2] == "delete":
                        self.issue("读取已删除的表 " + table, True)
                    self.edge(old[1], st["node"], "DATA", obj)
                else:
                    missing = lib == "WORK"
                    if missing:
                        self.issue("WORK 缺少生产者 " + table, True)
                    elif lib == "WRK" and table not in self.d["external"]:
                        self.issue("请核对外部输入 " + table)
                    self.inputs.append(
                        dict(
                            table=table,
                            node=st["node"],
                            version=0,
                            source_type="MISSING"
                            if missing
                            else "PREVIOUS_RUN"
                            if table in self.d["external"]
                            else "EXTERNAL",
                            lineage_boundary=not missing,
                        )
                    )
                if old or lib != "WORK":
                    self.readers.setdefault(physical, set()).add(st["node"])
                st["reads"].append(
                    dict(table=table, id=obj, physical=physical, producer=old[3] if old else None)
                )
                dest = "inputs"
            else:
                if old:
                    self.edge(old[1], st["node"], "STATE", table)
                for r in self.readers.pop(physical, set()):
                    self.edge(r, st["node"], "STATE", table)
                self.versions[physical] = (version + 1, st["node"], op, st["id"])
                st["writes"].append(
                    dict(
                        table=table, id=table + "@" + str(version + 1), physical=physical, action=op
                    )
                )
                dest = "outputs"
            if table not in st[dest]:
                st[dest].append(table)
            if table not in node[dest]:
                node[dest].append(table)

    def run(self):
        for unreadable in self.p.blocked:
            if unreadable.startswith("campaigns/" + self.c + "/"):
                self.issue("无法读取源程序 " + unreadable)
        if not self.d["order"]:
            self.issue("没有选定执行实例", True)
        for i, k in enumerate(self.d["order"]):
            self.n = i
            self.path = k
            self.line = 1
            self.col = 0
            self.pos = 0
            f = self.p.files[k]
            self.nodes.append(
                dict(path=k, id=i, stage=f["stage"], rev=f["rev"], inputs=[], outputs=[])
            )
            self.emit("/* ===== " + safe(k) + " ===== */")
            self.walk(f["text"])
            self.flush()
        for v in reversed(list(self.variables.values())):
            v["direct_nodes"] = v["nodes"].copy()
            for key in v["parents"]:
                parent = self.variables[key]
                parent["nodes"] = unique(parent["nodes"] + v["nodes"])
        for v in self.variables.values():
            if v["value"] is None and v["nodes"]:
                self.n = v["nodes"][0]
                self.path = self.nodes[self.n]["path"]
                self.line = next(r["line"] for r in self.refs if r["binding"] == v["id"])
                self.issue(
                    ("取值冲突 " if v["conflict"] else "缺少取值 ") + "&" + v["name"], key=v["id"]
                )
        if not any("WRK.BASE" in n["outputs"] for n in self.nodes):
            self.issue("未定位 WRK.BASE，请核实分析范围")
        base_columns = self.p.meta.get(self.c + "/WRK.BASE", [])
        if base_columns:
            from .lineage import lineage

            attrs = lineage(self.steps, self.p.meta, self.c)["attributes"]
            final = next((w["id"] for s in reversed(self.steps) for w in reversed(s["writes"])
                          if w["table"] == "WRK.BASE"), None)
            found = {a["field"] for a in attrs if a["version"] == final}
            if found != set(base_columns):
                self.issue(
                    "Base 结构需核对，未推得列 " + ", ".join(sorted(set(base_columns) - found)[:20])
                    + "，仅代码中存在 " + ", ".join(sorted(found - set(base_columns))[:20])
                )
        for n in self.nodes:
            for f in self.filelogs.get(n["path"], []):
                if f["stamp"] < self.p.files[n["path"]]["stamp"]:
                    self.n = n["id"]
                    self.path = n["path"]
                    self.line = 1
                    self.issue("参考日志早于源文件修改时间，需核实版本")
        for a, b in [("预统计", "质检"), ("质检", "渠道")]:
            for x in self.nodes:
                for y in self.nodes:
                    if x["stage"] == a and y["stage"] == b:
                        self.edge(x["id"], y["id"], "ORDER", a + " → " + b)
                        if x["id"] > y["id"]:
                            self.issue("顺序冲突 " + a + " → " + b, True)
        for pair in self.d["constraints"]:
            if len(pair) != 2 or any(k not in self.d["order"] for k in pair):
                self.issue("人工约束节点不存在", True)
                continue
            a, b = map(self.d["order"].index, pair)
            self.edge(a, b, "ORDER", "人工排序")
            if a >= b:
                self.issue("人工约束与执行顺序冲突", True)
        for issue in self.issues:
            issue["review_key"] = digest(
                [
                    issue["id"],
                    self.d["order"],
                    self.d["run"],
                    self.d["manual"],
                    self.d["resources"],
                    self.p.scanid,
                ]
            )[:24]
            issue["reason"] = (
                self.d["accepted"].get(issue["review_key"], "") if not issue["block"] else ""
            )
        return dict(
            nodes=self.nodes,
            edges=self.edges,
            steps=self.steps,
            inputs=self.inputs,
            issues=self.issues,
            variables=list(self.variables.values()),
            references=self.refs,
            invocations=self.invocations,
            includes=self.includes,
            resources=sorted(self.resources),
            profiles=[self.profiles[k] for k in sorted(self.used)],
            comments=self.comments,
            mapping=self.map,
            standardized="\n".join(self.lines) + "\n",
        )


def analyze(p, reg, c, draft):
    logs = {}
    for _ in range(4):
        s = Session(p, reg, c, draft, logs)
        result = s.run()
        if logs == s.found:
            return result
        logs = s.found
    raise ValueError("日志取值依赖不稳定，请更换参考批次或明确输入")
