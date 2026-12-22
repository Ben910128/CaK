"""Build an offline zip. No workspace, cache, review or unverified sample is copied."""

import hashlib
import json
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TARGET = ROOT / "CaK-Windows.zip"


def build():
    names = [
        "start.py",
        "install.py",
        "control.py",
        "version.json",
        "requirements-sftp.txt",
        "web/intake.js",
        "web/intake.css",
        "tests/test_intake.py",
        "integrations/workflow.md",
        "integrations/launch.py",
        "Deploy.md",
        "Guide.md",
        "tests/test_deploy.py",
        "harness.py",
        "Harness.md",
        "tests/test_harness.py",
        "deliver.py",
        "Delivery.md",
        "web/reader.html",
        "web/delivery.js",
        "web/delivery.css",
        "tests/test_delivery.py",
        "start_demo.py",
        "start_advanced.py",
        "test_advanced.py",
        "start_discovery.py",
        "discovery_files.json",
        "M3-M5.md",
        "web/knowledge.js",
        "web/knowledge.css",
        "tests/test_knowledge.py",
        "advanced_files.json",
        "Advanced.md",
        "README.md",
        "Design.md",
        "TD-Walkthrough.html",
        "ground_demo.py",
        "web/ground.css",
        "web/ground.js",
        "GroundTruth.md",
        "tests/test_ground.py",
        "AGENTS.md",
        ".gitignore",
        "build.py",
        "sample_files.json",
        "tests/test_cak.py",
        "web/index.html",
        "web/app.js",
        "web/fields.js",
        "web/app.css",
    ]
    for pattern in (
        "cak/*.py",
        ".agents/skills/cak*/SKILL.md",
        ".agents/skills/cak*/agents/openai.yaml",
    ):
        names.extend(sorted(f.relative_to(ROOT).as_posix() for f in ROOT.glob(pattern)))
    samples = json.loads((ROOT / "sample_files.json").read_text(encoding="utf8"))
    for key, expected in samples.items():
        if not key.startswith(("example/source/", "example/metadata/")) or ".." in key:
            raise ValueError(key)
        if hashlib.sha256((ROOT / key).read_bytes()).hexdigest() != expected:
            raise ValueError("示例已改变，请恢复原样后再打包 " + key)
        names.append(key)
    advanced = json.loads((ROOT / "advanced_files.json").read_text(encoding="utf8"))
    for rel, info in advanced.items():
        if (rel != "config.json" and not rel.startswith(("source/", "metadata/"))) or ".." in rel:
            raise ValueError(rel)
        key = "advanced/" + rel
        if hashlib.sha256((ROOT / key).read_bytes()).hexdigest() != info["sha256"]:
            raise ValueError("高级示例与清单不一致 " + key)
        names.append(key)
    discovery = json.loads((ROOT / "discovery_files.json").read_text(encoding="utf8"))
    for key, expected in discovery.items():
        if ".." in key or not (key.startswith("discovery_lab/source/campaigns/") or key in (
            "discovery_lab/metadata/source_tables/retail.csv",
            "discovery_lab/config.json", "samples/attributes.csv","samples/mapping_reviewed.csv"
        )):
            raise ValueError(key)
        if hashlib.sha256((ROOT / key).read_bytes()).hexdigest() != expected:
            raise ValueError("属性示例与清单不一致 " + key)
        names.append(key)
    tmp = TARGET.with_suffix(".tmp")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as out:
        for key in names:
            p = ROOT / key
            if p.is_symlink() or p.resolve() != p:
                raise ValueError("不能打包链接 " + key)
            out.write(p, "CaK/" + key)
        for d in [
            "source/campaigns",
            "source/logs",
            "source/macros",
            "source/includes",
            "metadata/source_tables",
            "metadata/campaign_base",
        ]:
            out.writestr("CaK/workspace/" + d + "/", b"")
    with zipfile.ZipFile(tmp) as z:
        if z.testzip():
            raise ValueError("压缩包校验失败")
    tmp.replace(TARGET)
    print(TARGET)


if __name__ == "__main__":
    build()
