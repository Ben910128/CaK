"""Bounded, project-local workbench diagnostics. Never serialize request bodies."""

import json
import re
import secrets
import threading
import time
import traceback
from contextlib import contextmanager
from pathlib import Path

from .intake import local
from .project import now

VERSION = json.loads(
    (Path(__file__).resolve().parents[1] / "version.json").read_text()
)["version"]
LOCK = threading.Lock()
LIMIT = 1024 * 1024
ACTIONS = set(
    (
        "startup project inspect recommend source macro baseline delivery knowledge save publish "
        "approveMacro reference submit env configure connection lookup sync prepare fetch import "
        "mappings saveMappings previewMapping clientError verify"
    ).split()
)
COUNTS = ("changed", "retired", "unchanged", "logs", "checked", "tables", "columns")


def paths(root):
    return (local(root, ".cak/workbench.jsonl"), local(root, ".cak/workbench.1.jsonl"))


def append(root, event):
    try:
        with LOCK:
            current, previous = paths(root)
            current.parent.mkdir(parents=True, exist_ok=True)
            if current.exists() and current.stat().st_size >= LIMIT:
                current.replace(previous)
            with current.open("a", encoding="utf8") as out:
                out.write(json.dumps(event, ensure_ascii=False) + "\n")
    except (OSError, ValueError):
        # A diagnostics failure must never convert a completed review to a failure.
        return False
    return True


def recent(root):
    with LOCK:
        current, previous = paths(root)
        events = []
        for p in (current, previous):
            if not p.is_file():
                continue
            for line in reversed(
                p.read_text(encoding="utf8", errors="replace").splitlines()
            ):
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    events.append(row)
                if len(events) >= 300:
                    break
            if len(events) >= 300:
                break
    return dict(events=events, path=str(current), version=VERSION)


def summary(event, result):
    if isinstance(result, dict):
        for key in COUNTS:
            if type(result.get(key)) is int:
                event[key] = result[key]
        for key in ("skipped", "candidates", "issues"):
            if isinstance(result.get(key), list):
                event[key] = len(result[key])
        if isinstance(result.get("result"), dict):
            analysis = result["result"]
            for key in ("nodes", "issues", "includes"):
                if isinstance(analysis.get(key), list):
                    event[key] = len(analysis[key])
        if event.get("skipped"):
            event.update(level="WARN", code="PERMISSION_SKIPPED")


@contextmanager
def request_log(root, request, channel="web"):
    start = time.monotonic()
    action = request.get("action")
    event = dict(
        time=now(),
        version=VERSION,
        id=secrets.token_hex(6),
        level="INFO",
        channel=channel,
        action=action if isinstance(action, str) and action in ACTIONS else "other",
    )
    cid = request.get("id") if action in ("lookup", "sync") else request.get("campaign")
    if isinstance(cid, str) and re.fullmatch("[a-zA-Z0-9]{9}", cid):
        event["campaign"] = cid.upper()
    try:
        yield event
    except Exception as exc:
        match = re.match(r"^\[([A-Z_]{2,40})\]", str(exc))
        frames = traceback.extract_tb(exc.__traceback__)[-6:]
        event.update(
            level="ERROR",
            code=match[1] if match else type(exc).__name__,
            trace=" → ".join(
                f"{Path(f.filename).name}:{f.lineno} {f.name}" for f in frames
            ),
        )
        if isinstance(exc, OSError) and exc.errno is not None:
            event["errno"] = exc.errno
        raise
    finally:
        event["ms"] = round((time.monotonic() - start) * 1000)
        append(root, event)
