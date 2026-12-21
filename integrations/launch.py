"""Resolve the active local CaK installation without a shell or PATH changes."""

import json
import runpy
import sys
from pathlib import Path

base = Path(__file__).resolve().parent
release = json.loads((base / "installed.json").read_text(encoding="utf8"))["release"]
engine = (base / "releases" / release).resolve()
if engine.parent != base / "releases":
    raise ValueError("无效的 CaK 安装路径")
sys.path.insert(0, str(engine))
sys.dont_write_bytecode = True
for stream in (sys.stdout, sys.stderr):
    if hasattr(stream, "reconfigure"):
        stream.reconfigure(encoding="utf8")
runpy.run_path(str(engine / "control.py"), run_name="__main__")
