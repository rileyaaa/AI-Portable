"""Pure-data launch profiles. No user-supplied code, CLI fragments or environment keys."""
from pathlib import Path
import ipaddress
import json
import os
import re
import socket
import stat
import sys
import tempfile
import time
import tomllib
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
MODE = ('safe', 'smart')
PROFILE = dict(model=str, effort=str)
SCHEMAS = {
    'codex': {
        'start': dict(mode=MODE, login=('menu','browser','account_json','api'), workspace=str),
        'browser': PROFILE, 'api': dict(**PROFILE, models=list, base_url=str),
        'account_json': dict(**PROFILE, models=list),
        'tools': dict(web_search=('disabled','cached','indexed','live'),
                      image_storage=('workspace','codex_home'), smart_browser=bool, proxy_children=bool),
        'advanced': dict(verbosity=('', 'low','medium','high'),
                         reasoning_summary=('', 'auto','concise','detailed','none'),
                         use_memories=('', 'true','false'), tui_animations=('', 'true','false'),
                         tui_copy_on_select=('', 'auto','always','never'),
                         auto_compact_limit=range(2**31), max_agent_threads=range(10001)),
    },
    'antigravity': {
        'start': dict(mode=MODE, workspace=str, model=str, effort=str),
        'display': dict(screen=str, display=str),
        'advanced': dict(shared_server=bool, remote_control=bool),
    },
    'network': {'proxy': dict(host=str, port=range(65536), protocol=('auto','http','socks5'),
                              timeout=range(1,16))},
}


def regular(path):
    for entry in [*reversed(path.parents), path]:
        meta = entry.lstat()
        if (stat.S_ISLNK(meta.st_mode) or getattr(meta, 'st_file_attributes', 0) & 1024
                or (stat.S_ISREG(meta.st_mode) and meta.st_nlink != 1)):
            raise ValueError('拒绝链接路径 ' + str(entry))
    return path


def plain(value):
    return type(value) is str and len(value) <= 512 and value.isprintable() and value == value.strip()


def validate(name, data):
    schema = SCHEMAS[name]
    if data.keys() != schema.keys():
        raise ValueError('配置分区缺失或多余 ' + repr(data.keys() ^ schema.keys()))
    for group, fields in schema.items():
        opts = data[group]
        if type(opts) is not dict or opts.keys() != fields.keys():
            raise ValueError(group + ' 需要字段 ' + ', '.join(fields))
        for key, kind in fields.items():
            value = opts[key]
            if isinstance(kind, (tuple,range)):
                valid = type(value) is type(kind[0]) and value in kind
            elif kind is list:
                valid = (type(value) is list and len(value) <= 100 and
                         all(plain(m) and m and not m.startswith('-') for m in value))
            else:
                valid = plain(value) if kind is str else type(value) is kind
            if key == 'model' and valid:
                valid = (not value.startswith('-') and
                         (name != 'codex' or group == 'browser' or value != 'ask' or bool(opts['models'])))
            if key == 'base_url' and valid and value:
                try:
                    url = urlsplit(value)
                    port = url.port
                    valid = bool(url.hostname and url.scheme in ('http','https') and
                                 (port is None or 1 <= port <= 65535) and
                                 not (url.username or url.password or url.query or url.fragment))
                except ValueError:
                    valid = False
            if key == 'host' and valid and value != 'localhost':
                try:
                    ipaddress.ip_address(value)
                    valid = '%' not in value
                except ValueError:
                    valid = False
            if not valid:
                raise ValueError(f'{group}.{key} 无效，请检查类型和可选值')
    return data


def load(name, root=ROOT, *, verify_pristine=False):
    path = root / 'config' / (name + '.toml')
    try:
        if regular(path).stat().st_size > 65536:
            raise ValueError('文件超过 64 KiB')
        data = validate(name, tomllib.loads(path.read_text(encoding='utf-8-sig')))
        folder = data.get('start', {}).get('workspace')
        if folder:
            if re.search(r'[:*?"<>|]|(^|[\\/])\.\.([\\/]|$)', folder) or folder.startswith(('\\','/')):
                raise ValueError('start.workspace 超出 work')
            base = root / 'work'
            try:
                work = regular(base / folder)
            except FileNotFoundError:
                # The read-only scanner must accept the clean package even
                # before the launcher has made work/. A selected subdirectory
                # or a dangling link never receives this exception.
                if not verify_pristine or folder != "." or os.path.lexists(base):
                    raise
            else:
                if not work.is_dir() or not work.resolve().is_relative_to(base.resolve()):
                    raise ValueError('start.workspace 需要 work 内的已有目录')
        if name == "antigravity":
            for section, key, choices in [
                ("display", "screen", ("", "always", "default", "never")),
                ("display", "display", ("", "context", "all", "quiet", "off")),
                ("start", "effort", ("", "none", "low", "medium", "high", "xhigh", "max")),
            ]:
                if data[section][key] not in choices:
                    raise ValueError(f"{section}.{key} 取值无效")
        if name == "codex":
            for section in ("api", "account_json"):
                if data[section]["effort"] == "ask":
                    raise ValueError(f"{section}.effort 只接受固定值或留空")
        return data
    except (ValueError, OSError) as exc:
        raise ValueError(f'{path.name} - {exc}') from None


def remaining(deadline):
    left = deadline - time.monotonic()
    if left <= 0:
        raise TimeoutError("proxy handshake timed out")
    return left


def recv(sock, n, deadline=None):
    result = bytearray()
    while len(result) < n:
        if deadline is not None:
            sock.settimeout(remaining(deadline))
        part = sock.recv(n - len(result))
        if not part:
            raise OSError("proxy disconnected")
        result.extend(part)
    return bytes(result)


def dial(host, port, deadline):
    # Configuration permits only literal IPs or localhost. Both localhost
    # addresses share a single deadline, without an external DNS lookup.
    for address in (("127.0.0.1", "::1") if host == "localhost" else (host,)):
        try:
            return socket.create_connection((address, port), remaining(deadline))
        except OSError as error:
            last_error = error
    raise last_error


def http_status(conn, deadline):
    # Require a complete, bounded CONNECT response. This proves the proxy
    # accepted the tunnel request, not that a provider TLS/account is healthy.
    header = bytearray()
    while b"\r\n\r\n" not in header:
        if len(header) >= 16384:
            raise OSError("proxy response headers too long")
        conn.settimeout(remaining(deadline))
        part = conn.recv(min(4096, 16384 - len(header)))
        if not part:
            raise OSError("incomplete proxy response")
        header.extend(part)
    status = header.split(b"\r\n", 1)[0]
    match = re.fullmatch(rb"HTTP/1\.[01] ([1-5][0-9]{2})(?:[ \t][^\r\n]*)?", status)
    return int(match[1]) if match else None


def target_address(host, port):
    if type(host) is not str or not host or len(host) > 253 or type(port) is not int or not 1 <= port <= 65535:
        raise ValueError("模型服务目标主机或端口无效")
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        try:
            encoded = host.rstrip(".").encode("idna")
        except UnicodeError:
            raise ValueError("模型服务目标主机无效") from None
        if not encoded or len(encoded) > 253 or any(
                not re.fullmatch(rb"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", part)
                for part in encoded.split(b".")):
            raise ValueError("模型服务目标主机无效")
        display = encoded.decode("ascii").lower()
        wire = b"\x03" + bytes([len(encoded)]) + encoded
    else:
        if "%" in host:
            raise ValueError("模型服务目标不接受区域标识")
        display = str(ip)
        wire = (b"\x01" if ip.version == 4 else b"\x04") + ip.packed
    authority = ("[" + display + "]" if ":" in display else display) + ":" + str(port)
    return display, authority, wire + port.to_bytes(2, "big")


def probe(host, port, protocol, target, timeout, *, target_port=443, tunnel=True):
    # One budget covers TCP connection and all reads/writes in this protocol.
    deadline = time.monotonic() + timeout
    with dial(host, port, deadline) as conn:
        def send(data):
            conn.settimeout(remaining(deadline))
            conn.sendall(data)

        if protocol == "http":
            if tunnel:
                _, authority, _ = target_address(target, target_port)
                send(f"CONNECT {authority} HTTP/1.1\r\nHost: {authority}\r\n\r\n".encode("ascii"))
                return http_status(conn, deadline) == 200
            # Existing loopback model route is intentionally direct. Identify
            # the separately selected proxy for other traffic without asking
            # a proxy to connect to its own loopback or claiming external reach.
            _, authority, _ = target_address(host, port)
            send(f"OPTIONS * HTTP/1.1\r\nHost: {authority}\r\nConnection: close\r\n\r\n".encode("ascii"))
            status = http_status(conn, deadline)
            return status is not None and status >= 200 and status not in (401, 407)
        send(b"\x05\x01\x00")
        if recv(conn, 2, deadline) != b"\x05\x00":
            return False
        if not tunnel:
            return True
        send(b"\x05\x01\x00" + target_address(target, target_port)[2])
        header = recv(conn, 4, deadline)
        if header[:3] != b"\x05\x00\x00":
            return False
        size = recv(conn, 1, deadline)[0] if header[3] == 3 else {1: 4, 4: 16}.get(header[3], 0)
        return bool(size and recv(conn, size + 2, deadline))


def connect(provider, port=0, root=ROOT, *, target_host=None, target_port=443):
    path = root / 'config/network.toml'
    old = regular(path).read_bytes()
    cfg = load('network', root)['proxy']
    host = cfg['host']
    port = port or cfg['port']
    if type(port) is not int or not 1 <= port <= 65535:
        raise ValueError('network.toml - proxy.port 须为 1 到 65535')
    protocols = ['socks5','http']
    default = {'codex':'chatgpt.com','antigravity':'accounts.google.com'}[provider]
    if provider != "codex" and target_host is not None:
        raise ValueError("Google 目标由官方帐号入口固定")
    target, _, _ = target_address(target_host if target_host is not None else default, target_port)
    local_model = provider == "codex" and target in ("127.0.0.1", "::1", "localhost")
    if local_model:
        try:
            with dial(target, target_port, time.monotonic() + cfg['timeout']):
                pass
        except OSError:
            raise ValueError("本机模型端口未能连接；本机模型始终直连，没有改变其他代理设置。") from None
    for protocol in protocols if cfg['protocol'] == 'auto' else [cfg['protocol']]:
        try:
            if not probe(host, port, protocol, target, cfg['timeout'],
                         target_port=target_port, tunnel=not local_model):
                continue
        except OSError:
            continue
        if cfg['port'] != port:
            new, count = re.subn(rb'(?m)^(\s*port\s*=\s*)[0-9]+(?=[ \t]*(?:#|\r?$))',
                                 lambda m:m[1]+str(port).encode(),old)
            if count != 1:
                raise ValueError('network.toml - 请手动设置 proxy.port')
            with tempfile.NamedTemporaryFile(dir=path.parent,delete=False) as out:
                tmp = Path(out.name)
                out.write(new)
            try:
                if regular(path).read_bytes() != old:
                    raise ValueError('network.toml 已被更改，请重试')
                os.replace(tmp,path)
            finally:
                tmp.unlink(missing_ok=True)
        uri_host = '['+host+']' if ':' in host else host
        return dict(protocol=protocol,host=host,port=port,url=f'{protocol}://{uri_host}:{port}',
                    model_route='local-direct' if local_model else 'proxy-tunnel')
    raise ValueError('network.toml - 代理握手失败，请检查端口或协议。没有切换直连。')


if __name__ == '__main__':
    if sys.argv[1:] == ["check"]:
        try:
            for profile in SCHEMAS:
                load(profile, verify_pristine=True)
        except (ValueError, OSError):
            # A diagnostic can be shared. Never log TOML values or errors
            # potentially containing sensitive text from those files.
            print("PORTABLE_PROFILES=INVALID")
            sys.exit(2)
        print("PORTABLE_PROFILES=OK")
        sys.exit(0)
    try:
        if len(sys.argv) == 2:
            result = load(sys.argv[1])
        elif len(sys.argv) == 3:
            result = connect(sys.argv[1], int(sys.argv[2]))
        elif len(sys.argv) == 5:
            result = connect(sys.argv[1], int(sys.argv[2]), target_host=sys.argv[3], target_port=int(sys.argv[4]))
        else:
            raise ValueError("无效的内部代理检查参数")
        print(json.dumps(result,ensure_ascii=True))
    except (ValueError, OSError) as error:
        print(json.dumps(dict(error=str(error)),ensure_ascii=True))
        sys.exit(2)
