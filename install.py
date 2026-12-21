"""Per-user offline install. No external packages, shell scripts or editor settings."""

import argparse
import hashlib
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def sha(data):
    return hashlib.sha256(data).hexdigest()


def pack(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def runtime():
    paths = ["control.py", "harness.py", "start.py", "version.json", "advanced_files.json"]
    for glob in (
        "cak/*.py",
        "web/*.html",
        "web/*.js",
        "web/*.css",
        ".agents/skills/cak*/SKILL.md",
        ".agents/skills/cak*/agents/openai.yaml",
    ):
        paths.extend(p.relative_to(ROOT).as_posix() for p in ROOT.glob(glob))
    data = {}
    for rel in paths:
        src = ROOT / rel
        if src.resolve() != src:
            raise ValueError("安装源不能使用链接")
        data[rel] = src.read_bytes()
    for key, entry in json.loads(data["advanced_files.json"]).items():
        if ".." in key or not (key == "config.json" or key.startswith(("source/", "metadata/"))):
            raise ValueError("示例路径不正确")
        rel = "advanced/" + key
        src = ROOT / rel
        if src.resolve() != src or sha(src.read_bytes()) != entry["sha256"]:
            raise ValueError("示例清单校验失败")
        data[rel] = src.read_bytes()
    return data


def entries():
    flow = (ROOT / "integrations/workflow.md").read_text(encoding="utf8")
    prompt = "在当前项目中分析 SAS Campaign、追溯属性和字段血缘、处理 CaK 人工审核交接与任务恢复。"
    return {
        ".cak/launch.py": (ROOT / "integrations/launch.py").read_bytes(),
        ".agents/skills/cak/SKILL.md": (
            f"---\nname: cak\ndescription: {prompt}\n---\n\n" + flow
        ).encode(),
        ".agents/skills/cak/agents/openai.yaml": (
            'interface:\n  display_name: "CaK · Code as Knowledge"\n'
            '  short_description: "在当前业务目录分析 SAS、审核执行链并恢复任务"\n'
            '  default_prompt: "请用 $cak 查看当前项目进度和待审核事项。"\n'
        ).encode(),
        ".copilot/agents/cak.agent.md": (
            f"---\nname: CaK\ndescription: {prompt}\nuser-invocable: true\n---\n\n" + flow
        ).encode(),
        ".codex/agents/cak.toml": (
            f'name = "cak"\ndescription = "{prompt}"\ndeveloper_instructions = """\n'
            + flow
            + '"""\n'
        ).encode(),
    }


def checked(home, rel):
    dest = home / rel
    if home not in dest.resolve().parents or dest.resolve() != dest:
        raise ValueError(f"不写入链接目录 {dest}")
    return dest


def replace(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        f.write(data)
        tmp = Path(f.name)
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def install(home, check=False):
    home = home.resolve()
    manifest = checked(home, ".cak/installed.json")
    old = json.loads(manifest.read_bytes()) if manifest.exists() else {}
    if manifest.exists() and old.get("product") != "CaK":
        raise ValueError("安装记录冲突，未覆盖")
    data = runtime()
    version = json.loads(data["version.json"])["version"]
    release = sha(pack({k: sha(v) for k, v in data.items()}))[:20]
    directory = checked(home, ".cak/releases/" + release)
    files = entries()
    record = dict(
        product="CaK", version=version, release=release, files={k: sha(v) for k, v in files.items()}
    )
    for rel, blob in files.items():
        p = checked(home, rel)
        if (
            p.exists()
            and p.read_bytes() != blob
            and sha(p.read_bytes()) != old.get("files", {}).get(rel)
        ):
            raise ValueError(f"已有同名文件或用户改动，保留原文件 {p}")
    if directory.exists():
        for rel, blob in data.items():
            path = checked(home, directory.relative_to(home) / rel)
            if not path.is_file() or path.read_bytes() != blob:
                raise ValueError("已安装的程序内容与清单不一致")
    if check:
        if (
            old != record
            or not directory.exists()
            or any(
                not (home / k).is_file() or (home / k).read_bytes() != v for k, v in files.items()
            )
        ):
            raise ValueError("当前版本尚未安装或入口文件不完整")
    else:
        directory.parent.mkdir(parents=True, exist_ok=True)
        if not directory.exists():
            with tempfile.TemporaryDirectory(dir=directory.parent) as tmp:
                stage = Path(tmp) / "payload"
                for rel, blob in data.items():
                    p = stage / rel
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_bytes(blob)
                stage.rename(directory)
        for rel, blob in files.items():
            dest = home / rel
            if not dest.exists() or dest.read_bytes() != blob:
                replace(dest, blob)
        replace(manifest, pack(record))
    return dict(
        version=version,
        engine=str(directory),
        launcher=str(home / ".cak/launch.py"),
        integrations=list(files)[1:],
        verified=check,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf8")
    try:
        print(pack(install(Path.home(), args.check)).decode())
    except (ValueError, OSError, KeyError) as exc:
        print(f"CaK · {exc}", file=sys.stderr)
        sys.exit(1)
