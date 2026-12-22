"""Project-wide, analysis-only prefix mappings into the local source tree."""

import json
import re

from .intake import load, local, save
from .project import DEFAULT, SHARED, digest


def prefix(path):
    return path.strip().replace("\\", "/").rstrip("/") + "/"


def rules(root, rows):
    result = {}
    seen = set()
    for row in rows:
        old = prefix(row["original"])
        new = prefix(row["target"])
        if (
            old in ("/", "//")
            or ".." in old.split("/")
            or any(ord(c) < 32 for c in old)
        ):
            raise ValueError("请填写明确的来源目录前缀，不能使用上级目录")
        if old.casefold() in seen:
            raise ValueError("来源目录不能重复 " + old)
        seen.add(old.casefold())
        if new.startswith("source/"):
            new = new[len("source/") :]
        if (
            not new
            or new.startswith("/")
            or new.split("/")[0].casefold() in ("campaigns", "logs")
        ):
            raise ValueError("目标须为项目 source 下的公共资源子目录")
        target = local(root, "source/" + new.rstrip("/"))
        if target.exists() and not target.is_dir():
            raise ValueError("目标不是目录 " + new)
        result[old] = new
    return result


def effective(defaults, custom):
    # The most specific whole directory wins. Manual mappings win ties.
    merged = {}
    for old, new in [*defaults.items(), *custom.items()]:
        merged[prefix(old).casefold()] = (prefix(old), prefix(new))
    return dict(merged.values())


def resolve(paths, key):
    for old, new in sorted(paths.items(), key=lambda pair: -len(pair[0])):
        if key.casefold().startswith(old.casefold()):
            return new.strip("/") + "/" + key[len(old) :]
    return None


def configured_paths(cfg, registry):
    paths = {**cfg["paths"], **registry.get("paths", {})}
    for entry in registry.get("campaigns", {}).values():
        paths[entry["path"] + "/"] = "campaigns/" + entry["campaign"] + "/"
    return paths


def configure(project, registry):
    paths = configured_paths(project.cfg, registry)
    custom = rules(project.root, load(project.root, "mappings", []))
    project.mapped_roots = tuple(sorted(set(custom.values())))
    project.shared = SHARED + project.mapped_roots
    project.cfg["paths"] = effective(paths, custom)
    if custom:
        project.cfg["mapped_roots"]=list(project.mapped_roots)
        project.cfg["macro_search"] = sorted(
            set(project.cfg["macro_search"]) | set(custom.values())
        )


def edit(root, request):
    current = load(root, "mappings", [])
    rows = request.get("rows", current)
    custom = rules(root, rows)
    normalized = [dict(original=k, target=v) for k, v in custom.items()]
    if request["action"] == "saveMappings":
        if digest(current) != request.get("revision"):
            raise ValueError("路径映射已被其他窗口更新，请重新打开")
        save(root, "mappings", normalized)
    result = dict(rows=normalized, revision=digest(normalized))
    registry = load(root, "registry", {})
    config = {
        **DEFAULT,
        **json.loads((root / "config.json").read_text(encoding="utf-8-sig")),
    }
    paths = configured_paths(config, registry)
    if request["action"] == "mappings":
        result["automatic"] = {
            k: v for k, v in paths.items() if not v.startswith("campaigns/")
        }
    if request["action"] == "previewMapping":
        key = request["sample"].strip().replace("\\", "/")
        if not key or ".." in key.split("/") or not re.search(r"(?i)\.(sas|inc)$", key):
            raise ValueError("请输入具体的 .sas 或 .inc 文件路径")
        target = resolve(effective(paths, custom), key)
        available = bool(
            target
            and not registry.get("files", {}).get(target, {}).get("unavailable")
            and local(root, "source/" + target).is_file()
        )
        result.update(target=target, exists=available)
    return result
