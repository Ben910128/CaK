"""Run from VS Code or Python. No package downloads or shell scripts."""

import argparse
import sys
from pathlib import Path

from cak.agent import Agent
from cak.project import encode

from cak.web import serve

HERE = Path(__file__).resolve().parent


def main():
    parser = argparse.ArgumentParser(description="CaK · Code as Knowledge · 本机工作台")
    parser.add_argument(
        "action",
        nargs="?",
        default="serve",
        choices=["serve", "project", "inspect", "macro", "verify", "baseline", "trace", "discover"],
    )
    parser.add_argument("--workspace", type=Path)
    parser.add_argument("--mode", choices=["draft","published"], default="draft")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--port", type=int, default=8767)
    parser.add_argument("--no-browser", action="store_true")
    for opt in ("campaign", "id", "version", "table", "field", "step"):
        parser.add_argument("--" + opt)
    args = parser.parse_args()
    root = (args.workspace or HERE / ("example" if args.demo else "workspace")).resolve()
    a = Agent(root)
    try:
        if args.action != "serve":
            x = vars(args)
            if args.action == "trace":
                if not (args.field and args.table):
                    parser.error("trace 需要 --table 和 --field")
                x["action"] = "baseline"
            if args.action in ("baseline", "verify") and not args.version:
                versions = a.p.get("versions/" + str(args.campaign), [])
                if not versions:
                    parser.error("请先在 Web App 确认基线")
                x["version"] = versions[-1]["id"]
            result = a.query(x)
            if args.action == "project":
                result.pop("history")
                for m in result["macros"]:
                    m.pop("proposal")
            print(encode(result))
            return
    finally:
        a.close()
    serve(root, args.port, not args.no_browser)


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        main()
    except (ValueError, OSError, KeyError, TypeError) as e:
        print("CaK ·", e)
        sys.exit(1)
