"""Generate two offline CaK delivery archives in a fresh destination."""

from argparse import ArgumentParser
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from cak.agent import Agent

from cak.delivery import TITLES, generate


def deliver(root, destination, mode="draft"):
    dest = Path(destination).resolve()
    if dest.exists():
        raise ValueError("请选择尚不存在的交付目录，避免覆盖旧版本")
    root = Path(root).resolve()
    if root in dest.parents and dest.relative_to(root).parts[0] != "output":
        raise ValueError("工作区内仅允许交付到 output 下的新目录")
    agent = Agent(root)
    try:
        archives = generate(agent, {"mode": mode})
    finally:
        agent.close()
    dest.mkdir(parents=True)
    for kind, data in archives.items():
        name = TITLES[kind]
        with ZipFile(BytesIO(data)) as archive:
            if archive.testzip() is not None:
                raise ValueError("ZIP 完整性检查失败")
            archive.extractall(dest / name)
        (dest / (name + ".zip")).write_bytes(data)
    return dest


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--workspace", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    parser.add_argument("--mode", choices=["draft", "published"], default="draft")
    args = parser.parse_args()
    print(deliver(args.workspace, args.destination, args.mode))
