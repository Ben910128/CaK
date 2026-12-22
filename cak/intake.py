"""Project-scoped, read-only SFTP acquisition. No connection at import or scan time."""

import base64
import hashlib
import json
import socket
import os
import re
import stat
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path, PurePosixPath

from .project import digest, encode, now


def identifier(value):
    if not re.fullmatch("[A-Za-z0-9]{9}", value or ""):
        raise ValueError("Campaign ID 须为 9 位英文字母或数字")
    return value.upper()


def component(name):
    if (
        not name
        or re.search(r'[\\/:*?"<>|\x00-\x1f]', name)
        or name.endswith((".", " "))
        or re.fullmatch(
            r"(?i)(con|prn|aux|nul|com[0-9¹²³]|lpt[0-9¹²³]) *", name.split(".")[0]
        )
    ):
        raise ValueError("文件名不适合 Windows 或路径越界")
    return name


def local(root, rel):
    path = root
    for part in rel.split("/"):
        path /= component(part)
        if path.is_symlink() or path.resolve() != path:
            raise ValueError("项目管理路径不能是链接")
    return path


def load(root, name, default):
    path = local(root, ".cak/" + name + ".json")
    return json.loads(path.read_text(encoding="utf8")) if path.exists() else default


def save(root, name, value):
    path = local(root, ".cak/" + name + ".json")
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(encode(value).encode())
    Path(tmp.name).replace(path)


def remote_path(path):
    if (
        not re.fullmatch(r"/[^\\\x00-\x1f]+", path)
        or ".." in path.split("/")
        or path.startswith("//")
    ):
        raise ValueError("请填写 Linux 绝对目录，不能使用上级路径")
    path = str(PurePosixPath(path))
    if path == "/":
        raise ValueError("请选择具体的业务目录")
    return path


DEFAULTS = dict(host="", port=22, user="", fingerprint="", export="", roots=[])


def settings(data):
    cfg = {k: str(data.get(k, "")).strip() for k in ("host", "user", "export")}
    try:
        cfg["port"] = int(data.get("port", 22))
    except (ValueError, TypeError):
        raise ValueError("SFTP 端口必须为 1 至 65535 的整数") from None
    cfg["fingerprint"] = str(data.get("fingerprint", "")).strip().rstrip("=")
    if cfg["fingerprint"] and not re.fullmatch(
        r"SHA256:[A-Za-z0-9+/]{43}", cfg["fingerprint"]
    ):
        raise ValueError("请输入管理员确认的 SHA256: 开头的完整主机指纹")
    if (
        not re.fullmatch(r"[\w.:-]+", cfg["host"])
        or not cfg["user"]
        or not 0 < cfg["port"] < 65536
    ):
        raise ValueError("请检查 SFTP 主机、端口和用户名")
    if re.fullmatch(r"[^:]+:\d+", cfg["host"]):
        raise ValueError("请把主机和端口填在各自的输入框中")
    if cfg["export"]:
        cfg["export"] = remote_path(cfg["export"])
        if re.search(r"['%&;]", cfg["export"]):
            raise ValueError("Metadata 输出路径含 SAS 特殊字符")
    roots = []
    for item in data["roots"]:
        kind = item["kind"]
        if kind not in ("code", "macros", "includes", "logs"):
            raise ValueError("未知的目录类型")
        path = item["path"].strip()
        if kind == "logs":
            if not Path(path).is_absolute():
                raise ValueError("请填写本机同步目录的绝对路径")
            path = str(Path(path))
        else:
            path = remote_path(path)
        name = component(item["name"].strip())
        if not re.fullmatch(r"[\w.-]+", name) or any(
            r["name"].casefold() == name.casefold() for r in roots
        ):
            raise ValueError("目录别名必须唯一，仅使用文字、数字、点、下划线和连字符")
        roots.append(
            dict(
                name=name,
                kind=kind,
                path=path,
                enabled=item.get("enabled", True) is True,
            )
        )
    cfg["roots"] = roots
    return cfg


def host_fingerprint(key):
    raw = hashlib.sha256(key.asbytes()).digest()
    return "SHA256:" + base64.b64encode(raw).decode("ascii").rstrip("=")


class HostVerificationError(ValueError):
    """Raised before authentication if the remote host is not verified."""


class VerifyHost:
    def __init__(self, expected):
        self.expected = expected

    def missing_host_key(self, client, hostname, key):
        actual = host_fingerprint(key)
        if self.expected and self.expected == actual:
            return
        if self.expected:
            raise HostVerificationError(
                f"[HOST_CHANGED] {hostname} 的服务器指纹与配置不符。已停止登录，请联系管理员核实。"
            )
        raise HostVerificationError(
            f"[HOST_UNKNOWN] {hostname} 尚未验证。服务器提供的指纹为 {actual}。"
            "请向管理员独立核对后，在环境设置填写已确认的 SHA256 指纹，或配置 known_hosts。"
        )


def connection_error(ssh, exc, stage, endpoint):
    if isinstance(exc, HostVerificationError):
        return str(exc)
    if isinstance(exc, ssh.BadHostKeyException):
        return f"[HOST_CHANGED] {endpoint} 的主机密钥与 known_hosts 不符。已停止登录，请联系管理员。"
    if stage == "known_hosts":
        return "[HOST_FILE] 无法读取 SSH 主机记录，请检查用户目录下 .ssh/known_hosts 的格式和权限。"
    if isinstance(exc, socket.gaierror):
        return f"[DNS] 无法解析 {endpoint}。请核实主机名、公司网络和 VPN。"
    if isinstance(exc, ssh.BadAuthenticationType):
        return "[AUTH_METHOD] 服务器未接受账号密码登录方式。请向管理员核实该账号的认证要求。"
    if isinstance(exc, ssh.AuthenticationException):
        if "timeout" in str(exc).lower():
            return "[AUTH_TIMEOUT] 服务器未及时完成账号认证。请检查网络或联系管理员。"
        return "[AUTH_FAILED] 账号认证未通过。请核对用户名、域名前缀、密码及账号状态。"
    if stage == "sftp":
        return (
            "[SFTP_CHANNEL] 账号已登录，但无法打开 SFTP 通道。请核实账号的 SFTP 权限。"
        )
    if isinstance(exc, ssh.ssh_exception.NoValidConnectionsError):
        exc = next(iter(exc.errors.values()), exc)
    if isinstance(exc, ConnectionRefusedError):
        return f"[REFUSED] {endpoint} 拒绝连接。请核实 SFTP 主机、端口及服务状态。"
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return f"[TIMEOUT] 连接 {endpoint} 超时。请核实端口、公司网络、VPN 和防火墙。"
    if isinstance(exc, ssh.SSHException):
        return f"[SSH] 与 {endpoint} 的 SSH 握手失败。请核实端口是否提供 SFTP 以及服务器支持的算法。"
    return f"[NETWORK] 无法连接 {endpoint}（{type(exc).__name__}）。请核实网络和端口。"


@contextmanager
def connect(cfg, password):
    if not isinstance(password, str) or not password:
        raise ValueError("[PASSWORD_REQUIRED] 请输入本次 SFTP 登录密码。")
    try:
        import paramiko
    except ImportError as exc:
        raise ValueError(
            "请使用当前 Python 安装 requirements-sftp.txt 中的可选依赖"
        ) from exc
    client = paramiko.SSHClient()
    stage = "known_hosts"
    try:
        try:
            # A configured pin is verified by the policy before any password is sent.
            # Without a pin, only a pre-verified known_hosts entry can authorize login.
            pin = cfg.get("fingerprint", "")
            if not pin:
                client.load_system_host_keys()
            client.set_missing_host_key_policy(VerifyHost(pin))
            stage = "ssh"
            client.connect(
                cfg["host"],
                port=cfg["port"],
                username=cfg["user"],
                password=password,
                allow_agent=False,
                look_for_keys=False,
                timeout=15,
                auth_timeout=25,
                banner_timeout=20,
                channel_timeout=25,
            )
            stage = "sftp"
            sftp = client.open_sftp()
            sftp.get_channel().settimeout(45)
        except Exception as exc:
            endpoint = f"{cfg['host']}:{cfg['port']}"
            raise ValueError(connection_error(paramiko, exc, stage, endpoint)) from None
        yield sftp
    finally:
        client.close()


def enabled(cfg, *kinds):
    return [r for r in cfg["roots"] if r["enabled"] and r["kind"] in kinds]


def directories(client, base, skipped=None):
    try:
        if not stat.S_ISDIR(client.lstat(base).st_mode):
            raise ValueError(
                f"[DIRECTORY] 已登录，远端路径不是普通目录或是符号链接 {base}"
            )
        return client.listdir_attr(base)
    except PermissionError:
        if skipped is not None:
            skipped.append(base.rstrip("/") + "/")
            return []
        raise ValueError(f"[DIRECTORY_DENIED] 已登录，但无权列出目录 {base}") from None
    except FileNotFoundError:
        raise ValueError(
            f"[DIRECTORY_MISSING] 已登录，SFTP 中找不到目录 {base}。请核实登录后可见的路径。"
        ) from None
    except OSError:
        raise ValueError(
            f"[DIRECTORY_READ] 已登录，但读取远端目录失败 {base}"
        ) from None


def discover(client, cfg, cid, skipped=None):
    cid = identifier(cid)
    matches = []
    for r in enabled(cfg, "code"):
        for entry in directories(client, r["path"], skipped):
            if stat.S_ISDIR(entry.st_mode) and entry.filename[:9].upper() == cid:
                matches.append(
                    dict(
                        root=r["name"], path=r["path"] + "/" + component(entry.filename)
                    )
                )
    return sorted(matches, key=lambda x: x["path"])


def remote_files(client, base, types, skipped=None):
    todo = [("", base)]
    while todo:
        folder, parent = todo.pop()
        for entry in directories(client, parent, skipped):
            if stat.S_ISDIR(entry.st_mode):
                name = component(entry.filename)
                todo.append((folder + name + "/", parent + "/" + name))
            elif (
                stat.S_ISREG(entry.st_mode)
                and PurePosixPath(entry.filename).suffix.lower() in types
            ):
                name = component(entry.filename)
                yield (
                    folder + name,
                    parent + "/" + name,
                    entry.st_size,
                    entry.st_mtime * 10**9,
                )


def log_files(root, cid):
    base = Path(root)
    folders = [base] if base.name[:9].upper() == cid else base.iterdir()
    for directory in folders:
        if (
            directory.name[:9].upper() != cid
            or directory.is_symlink()
            or not directory.is_dir()
            or directory.resolve() != directory
        ):
            continue
        pending = [directory]
        while pending:
            for p in pending.pop().iterdir():
                if p.is_symlink() or p.resolve() != p:
                    continue
                if p.is_dir():
                    pending.append(p)
                elif p.is_file() and p.suffix.lower() == ".log":
                    s = p.stat()
                    yield (
                        p.relative_to(base).as_posix(),
                        str(p),
                        s.st_size,
                        s.st_mtime_ns,
                    )


def select(cfg, client, cid, previous, choice, skipped):
    matches = discover(client, cfg, cid, skipped)
    if not matches and skipped:
        return None, []
    if not matches:
        raise ValueError("启用的代码根目录下未找到该 ID")
    if previous:
        if (
            previous["server"] != [cfg["host"], cfg["port"]]
            or choice
            and choice != previous["path"]
        ):
            raise ValueError("已绑定其他来源，请在独立项目中分析另一来源")
        choice = previous["path"]
    if not choice and len(matches) > 1:
        return None, matches
    item = (
        next((m for m in matches if m["path"] == choice), None)
        if choice
        else matches[0]
    )
    if not item and any(choice.startswith(p) for p in skipped):
        return None, []
    if not item:
        raise ValueError("已选目录不在当前候选中，请核实路径和启用状态")
    return item, matches


def synchronize(root, cfg, client, cid, depth, choice="", force=False):
    cid = identifier(cid)
    state = load(root, "registry", dict(campaigns={}, files={}, paths={}))
    old = state["campaigns"].get(cid)
    skipped = []
    item, matches = select(cfg, client, cid, old, choice, skipped)
    if not item:
        return dict(candidates=matches, id=cid, skipped=skipped)
    server = [cfg["host"], cfg["port"]]
    if any(x["server"] != server for x in state["campaigns"].values()):
        raise ValueError("请为不同 SFTP 服务器使用独立项目")
    if not 1 <= depth <= 10:
        raise ValueError("Campaign 层级无效")
    campaign = "/".join(
        ([item["root"]] + ["campaigns"] * (depth - 2) if depth > 1 else []) + [cid]
    )
    if old:
        campaign = old["campaign"]
    code = "campaigns/" + campaign + "/"
    logs = "logs/" + campaign + "/"
    source = local(root, "source")
    if not old and any(local(source, p[:-1]).exists() for p in (code, logs)):
        raise ValueError("同名本地目录已存在，不能覆盖未托管的 Campaign")
    files = state["files"]
    batch = uuid.uuid4().hex
    changed = []
    fresh = {}
    seen = {}
    paths = {}

    def collect(prefix, items, owner, remote=True):
        for rel, path, size, stamp in items:
            key = prefix + rel
            dst = local(source, key)
            for i in range(1, len(key.split("/")) + 1):
                part = "/".join(key.split("/")[:i])
                if seen.setdefault(part.casefold(), part) != part:
                    raise ValueError("Windows 路径大小写冲突 " + part)
            if key in fresh:
                raise ValueError("来源路径冲突")
            prev = files.get(key)
            props = dict(owner=owner, path=path, bytes=size, mtime=stamp)
            if dst.exists():
                if not prev or digest(dst.read_bytes()) != prev["sha256"]:
                    raise ValueError("本地有未托管文件或修改，已取消同步 " + key)
                if (
                    not force
                    and not prev.get("unavailable")
                    and all(prev.get(k) == v for k, v in props.items())
                ):
                    fresh[key] = prev
                    continue
            if remote:
                try:
                    with client.open(path, "rb") as f:
                        data = f.read()
                except PermissionError:
                    skipped.append(path)
                    continue
            else:
                data = Path(path).read_bytes()
            if len(data) != size:
                raise ValueError("读取过程中大小变化，请重试 " + key)
            props["sha256"] = digest(data)
            staged = local(stage, key)
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(data)
            os.utime(staged, ns=(stamp, stamp))
            changed.append(key)
            fresh[key] = props

    home = local(root, ".cak")
    home.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=home) as tmp:
        stage = Path(tmp)
        collect(
            code,
            remote_files(client, item["path"], {".sas", ".inc", ".log"}, skipped),
            cid,
        )
        if not any(k.lower().endswith(".sas") for k in fresh):
            if skipped:
                return dict(id=cid, candidates=[], skipped=skipped, noScripts=True)
            raise ValueError("目标目录没有 SAS 脚本，保留原快照")
        campaign_skips = skipped.copy()
        for r in enabled(cfg, "macros", "includes"):
            folder = (
                ("common/macros/" if r["kind"] == "macros" else "includes/")
                + r["name"]
                + "/"
            )
            collect(
                folder,
                remote_files(client, r["path"], {".sas", ".inc"}, skipped),
                "shared",
            )
            paths[r["path"] + "/"] = folder
        for r in enabled(cfg, "logs"):
            collect(logs + r["name"] + "/", log_files(r["path"], cid), cid, False)
        # Access denial is not remote deletion. Keep last bytes but exclude them
        # from the active project until a later successful download.
        denied_dirs = tuple(p for p in skipped if p.endswith("/"))
        denied_files = set(skipped)
        unavailable = {}
        retired = []
        for k, v in files.items():
            if v["owner"] not in (cid, "shared") or k in fresh:
                continue
            if v["path"] in denied_files or v["path"].startswith(denied_dirs):
                unavailable[k] = dict(v, unavailable=True)
            else:
                retired.append(k)
        for key in retired:
            if not key.startswith((code, logs, "common/macros/", "includes/")):
                raise ValueError("清单中存在无效的归档路径")
            dst = local(source, key)
            if dst.exists() and digest(dst.read_bytes()) != files[key]["sha256"]:
                raise ValueError("旧文件有本地修改，取消同步 " + key)
        history = "history/" + batch
        save(root, history + "/before", state)
        applied = []
        try:
            for key in changed + retired:
                dest = local(source, key)
                prior = local(home, history + "/source/" + key)
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    if (
                        key not in files
                        or digest(dest.read_bytes()) != files[key]["sha256"]
                    ):
                        raise ValueError("同步过程中本地文件已变化 " + key)
                    prior.parent.mkdir(parents=True, exist_ok=True)
                    dest.replace(prior)
                applied.append((dest, prior))
                if key in fresh:
                    local(stage, key).replace(dest)
                files.pop(key, None)
            files.update(unavailable)
            files.update(fresh)
            state["shared_skipped"] = skipped[len(campaign_skips) :]
            state["paths"] = paths
            state["campaigns"][cid] = dict(
                item,
                campaign=campaign,
                server=server,
                time=now(),
                batch=batch,
                skipped=campaign_skips,
            )
            save(root, "registry", state)
        except Exception:
            for dest, prior in reversed(applied):
                if prior.exists():
                    prior.replace(dest)
                else:
                    dest.unlink(missing_ok=True)
            raise
    return dict(
        id=cid,
        campaign=campaign,
        path=item["path"],
        skipped=skipped,
        changed=len(changed),
        retired=len(retired),
        unchanged=len(fresh) - len(changed),
        logs=sum(k.lower().endswith(".log") for k in fresh),
        batch=batch,
    )
