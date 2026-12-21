"""Conservative SAS lexical events. No execution, macro evaluator or database connection."""

import re

from .project import VERSION, digest

VAR = re.compile(r"(?<!&)&([a-z_]\w*)\.?", re.I)
CALL = re.compile(r"%([A-Za-z_]\w*)\b")
BUILTINS = set(
    "let include inc macro mend if then else do end while until to by put global local return goto abort sysfunc qsysfunc eval sysevalf str nrstr bquote nrbquote quote nrquote superq length scan substr upcase trim unquote symdel sysmacdelete syslput display input window run".split()
)
NAME = r"(?:[a-z_&][\w&.]*)"
TABLE = re.compile(
    r"\b(from\b|join\b|set\b|merge\b|update\b|data\b(?!\s*=)|create\s+(?:table|view)\b|insert\s+into\b|delete\s+from\b|drop\s+table\b|data\s*=|out\s*=|base\s*=)\s*("
    + NAME
    + r")",
    re.I,
)
SECRET = re.compile("password|passwd|secret|token|(^|_)pwd|api_key", re.I)


def comment_type(text):
    if re.search(r"(?i)\b(proc|data|set|quit|run|select|%let)\b[^;]*;", text):
        return "disabled_code"
    if re.search(r"(?i)change|update|修订|变更|修改|20\d{2}[-/]", text):
        return "history"
    if not re.search(r"[\w\u4e00-\u9fff]", text):
        return "decoration"
    return "business_or_explanation"


def hidden(value):
    return re.sub(
        r"""(?i)\b(password|passwd|pwd|token|secret|api_key)\s*=\s*(?:"[^"]*"|'[^']*'|[^\s;]+)""",
        r"\1=***",
        value,
    )


def mask(s):
    """Return code (strings blank), macro-visible text, and comment/data spans."""
    a = list(s)
    b = list(s)
    spans = []
    i = 0
    start = True

    def blank(arr, i, j):
        for n in range(i, j):
            if s[n] != "\n":
                arr[n] = " "

    while i < len(s):
        c = s[i]
        if s.startswith("/*", i) or s.startswith("%*", i) or (start and c == "*"):
            end = "*/" if s.startswith("/*", i) else ";"
            j = s.find(end, i + 1)
            kind = "comment" if j >= 0 else "unclosed"
            j = j + len(end) if j >= 0 else len(s)
            spans.append((i, j, kind))
            blank(a, i, j)
            blank(b, i, j)
            i = j
            continue
        if start and c.lower() in "cdl":
            m = re.match(r"(?:cards|datalines|lines)(4?)\s*;", s[i:], re.I)
            if m:
                end = ";;;;" if m[1] else ";"
                tail = re.search(r"(?m)^[ \t]*" + end + r"[ \t]*$", s[i + m.end() :])
                j = i + m.end() + tail.end() if tail else len(s)
                spans.append((i, j, "data" if tail else "unclosed"))
                blank(a, i, j)
                blank(b, i, j)
                i = j
                continue
        if c in "\"'":
            j = i + 1
            while j < len(s):
                if s[j] == c:
                    if j + 1 < len(s) and s[j + 1] == c:
                        j += 2
                        continue
                    j += 1
                    break
                j += 1
            blank(a, i, j)
            if c == "'":
                blank(b, i, j)
                # A name literal can start an assignment. Keep its opening
                # quote visible to events without resolving its contents.
                if s[j:j + 1].lower() == "n":
                    b[i] = "'"
            if "\n" in s[i:j] or s[j - 1] != c:
                spans.append((i, j, "literal"))
            start = False
            i = j
            continue
        if not c.isspace():
            start = c == ";"
        i += 1
    return "".join(a), "".join(b), spans


def split_args(s):
    out = []
    n = 0
    j = 0
    for i, c in enumerate(mask(s)[0]):
        if c == "(":
            n += 1
        if c == ")":
            n -= 1
        if c == "," and n == 0:
            out.append(s[j:i].strip())
            j = i + 1
    if s[j:].strip():
        out.append(s[j:].strip())
    return out


def calls(s):
    code = mask(s)[0]
    for m in CALL.finditer(code):
        name = m[1].lower()
        if name in BUILTINS:
            continue
        j = m.end()
        args = []
        tail = re.match(r"\s*\(", code[j:])
        if tail:
            i = j + tail.end()
            j = i
            depth = 1
            while j < len(s) and depth:
                depth += (code[j] == "(") - (code[j] == ")")
                j += 1
            args = split_args(s[i : j - 1])
        yield name, args, m.start(), j


def events(s):
    code, visible, spans = mask(s)
    start = 0
    for m in re.finditer(";", code):
        end = m.end()
        body = visible[start:end]
        if body.strip("; \t\r\n"):
            first = start + len(body) - len(body.lstrip())
            yield first, end, s[first:end]
        start = end
    if visible[start:].strip():
        first = start + len(visible[start:]) - len(visible[start:].lstrip())
        yield first, len(s), s[first:]


def definitions(f):
    s = f["text"]
    begin = None
    level = 0
    for hit in re.finditer(r"(?i)%(?:macro|mend)\b[^;]*;", mask(s)[0]):
        a, b = hit.span()
        st = s[a:b]
        if re.match(r"%macro\b", st, re.I):
            if not level:
                begin = (a, b, st)
            level += 1
        if re.match(r"%mend\b", st, re.I) and level:
            level -= 1
            if level:
                continue
            i, j, h = begin
            m = re.match(r"%macro\s+(\w+)\s*(?:\((.*?)\))?", h, re.I | re.S)
            if not m:
                continue
            args = split_args(m[2] or "")
            params = [
                (v.partition("=")[0].strip().lower(), v.partition("=")[2].strip()) for v in args
            ]
            yield dict(
                name=m[1].lower(),
                path=f["path"],
                rev=f["rev"],
                start=i,
                end=b,
                line=s.count("\n", 0, i) + 1,
                body_line=s.count("\n", 0, j) + 1,
                source=s[i:b],
                body=s[j:a],
                params=params,
                id=digest([f["path"], f["rev"], i, VERSION])[:24],
            )


def table_events(s):
    code = mask(s)[0]
    if re.match(r"(?i)\s*proc\s+compare\b", code):
        for m in re.finditer(r"(?i)\b(base|compare|out)\s*=\s*(" + NAME + ")", code):
            yield ("write" if m[1].lower() == "out" else "read"), m[2].upper()
        return
    for m in re.finditer(r"(?i)\bcntlin\s*=\s*(" + NAME + ")", code):
        yield "read", m[1].upper()
    for m in TABLE.finditer(code):
        op = re.sub(r"\s+", " ", m[1].lower()).strip()
        name = m[2].upper()
        if name in {"_NULL_", "_LAST_", "_ALL_", "SELECT", "WHERE", "STEP"}:
            continue
        if op in ("set", "merge", "data"):
            # Dataset options may contain nested parentheses and several names.
            clause = code[m.start(2):].split(";")[0]
            while "(" in clause:
                stripped = re.sub(r"\([^()]*\)", " ", clause)
                if stripped == clause:
                    break
                clause = stripped
            for token in clause.split():
                if "=" in token or not re.fullmatch(NAME, token, re.I):
                    break
                if token.lower() in ("end", "in", "key", "point", "nobs", "rename",
                                     "keep", "drop", "by", "view", "indsname", "open"):
                    break
                yield ("write" if op == "data" else "read"), token.upper()
        elif op in ("from", "join") or op.replace(" ", "") == "data=":
            yield "read", name
        elif op in ("update", "insert into", "delete from") or op.replace(" ", "") == "base=":
            yield "read", name
            yield "write", name
        elif op == "drop table":
            yield "delete", name
        else:
            yield "write", name


def profile(d):
    body = d["body"]
    code, visible, _ = mask(body)
    nested = sorted({n for n, *_ in calls(body)})
    ts = list(table_events(body))
    fragment = (
        not re.search(r"(?i)(?:^|;)\s*(?:proc|data|%let|%include|libname|options|filename)\b", code)
        and ";" not in code
    )
    blocks = []
    for a, b, st in events(body):
        for m in re.finditer(
            r"(?is)(?:^|\b(?:where|having|on|and)\s+)(.*?)(?=\b(?:where|having|and|group by|order by)\b|;|$)",
            st,
        ):
            v = m[0].strip()
            if not v:
                continue
            blocks.append(
                dict(
                    id=len(blocks) + 1,
                    line=d["body_line"] + body.count("\n", 0, a + m.start()),
                    text=v,
                )
            )
    dyn = bool(
        re.search(r"(?i)%(?:if|do|sysfunc|eval|goto|macro)\b|&&|call\s+symput|into\s*:", code)
    )
    required = {m[1].lower() for m in VAR.finditer(visible)} - {k for k, _ in d["params"]}
    fields = sorted(
        {m[1].upper() for m in re.finditer(r"(?i)\b([a-z_]\w*)\s*(?=[<>=]|\bis\b|\bin\b)", code)}
    )
    return dict(
        **d,
        type="片段" if fragment else "数据加工" if ts else "环境与控制",
        inputs=sorted({v for op, v in ts if op == "read"}),
        outputs=sorted({v for op, v in ts if op != "read"}),
        variables=sorted(required),
        fields=fields,
        nested=nested,
        blocks=blocks,
        dynamic=dyn,
        tree_template=None,
        sets=re.findall(r"(?i)%let\s+(\w+)", code),
        includes=re.findall(r"(?i)%inc(?:lude)?\s+([^;]+)", body),
        effects=re.findall(r"(?i)\b(?:libname|options|filename|%global|%symdel)\b[^;]*", body),
        analysis_version=VERSION,
    )


def registry(p):
    res = {}
    for f in p.files.values():
        if "%macro" not in f["text"].lower():
            continue
        for definition in definitions(f):
            k = definition["id"]
            d = p.get("profile/" + k)
            if not d:
                d = profile(definition)
                p.put("profile/" + k, d)
            res[k] = d
    for k, d in res.items():
        closure = set()
        todo = list(d["nested"])
        while todo:
            n = todo.pop()
            for x, v in res.items():
                if v["name"] == n and x not in closure:
                    closure.add(x)
                    todo.extend(v["nested"])
        d["dependencies"] = sorted(closure)
        d["signature"] = digest([k, d["dependencies"]])
        d["review"] = p.get("approval/" + d["signature"])
        d["proposal"] = p.proposals.get(k)
    p.db.commit()
    return res
