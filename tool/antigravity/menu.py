"""Portable menu for the pinned Google Antigravity CLI. Credentials belong to agy."""
import codecs
import contextlib
import ctypes
import hashlib
import json
import os
import re
import runpy
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
from dataclasses import asdict, dataclass, replace
from pathlib import Path, PureWindowsPath
from urllib.parse import urlsplit


BACK = 80
LOGIN_SECONDS = 600
STATUS_SECONDS = 20
VERIFY_SECONDS = 120
# File-token storage is fixed to this portable profile. Inspect slot names
# only: a failed status with a slot still present is not a fresh sign-out.
GOOGLE_TOKEN_STEMS = ("antigravity-cli/antigravity-oauth-token", "jetski-standalone-oauth-token")
GOOGLE_TOKEN_SUFFIXES = ("", "-unified", "-unified-session")
GOOGLE_RESTORE_PENDING = "home/.agy-google-restore.pending"
GOOGLE_BACKUP_ACTIONS = {"--antigravity-backup-export": "export", "--antigravity-backup-restore": "restore"}
AUTH_STATUS_UNKNOWN = ("无法确认 Google 登录状态，不会自动重新登录。"
                       "请检查便携目录或网络，必要时从菜单手动登录。[AGY-AUTH-STATUS]")
DISPLAY_SETTINGS_LIMIT = 16 * 1024
MODES = ("", "plan", "accept-edits", "auto")
EFFORTS = ("", "none", "low", "medium", "high", "xhigh", "max")
SCREENS = {"always": "减少闪烁（全屏缓冲）", "default": "终端原位显示（特殊页面可切屏）",
           "never": "始终原位显示（不切备用缓冲）"}
DISPLAYS = {"": "沿用官方设置", "context": "仅上下文", "all": "上下文、额度和重置时间",
            "quiet": "全部指标，减少工具输出和动画", "off": "不显示指标"}


def display_options(screen, display):
    options = {"altScreenMode": screen}
    if display:
        options["usageIndicators"] = (["context", "quota", "reset"] if display in ("all", "quiet")
                                      else ["context"] if display == "context" else [])
    if display == "quiet":
        options.update(verbosity="low", runningLightSpeed="off", showTips=False)
    return options


# The pinned CLI treats prompt and option values as opaque.
VALUE_FLAGS = set("""
    --agent --add-dir --conversation --resume -r --effort --input-format -i
    --prompt-interactive --json-schema --log-file --mode --model --output-format
    -p --print --prompt --print-timeout --project --settings
""".split())
HELP_FLAGS = {"-h", "--help", "--version", "-v"}
PRINT_FLAGS = {"-p", "--print", "--prompt"}
MANAGED_FLAGS = {"--project", "--log-file", "--settings", "--add-dir", "--json-schema"}
# These documented launch selections have mandatory values. Diagnose a
# trailing bare option before offering Google sign-in, not after it.
REQUIRED_START_VALUES = {"--conversation", "--model", "--effort", "--mode"}


class PortableError(Exception):
    pass


class InvalidPreferences(PortableError):
    """Recoverable content errors only. Unsafe paths always stop the launcher."""


class UnreadablePreferences(PortableError):
    """The existing file cannot be read. It must never enter the repair wizard."""


def say(message):
    print(message, file=sys.stderr, flush=True)


def ordinary(path):
    for item in [*reversed(path.parents), path]:
        try:
            info = item.lstat()
        except FileNotFoundError:
            return
        if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
            raise PortableError("便携文件存在硬链接。")
        if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
            raise PortableError("便携路径含有符号链接或目录联接。")


@dataclass(frozen=True)
class Preferences:
    model: str = ""
    effort: str = ""
    mode: str = ""
    proxy: str = ""
    workspace: str = "."
    screen: str = "always"
    proxy_last: str = ""
    display: str = ""

    def validate(self):
        if not all(isinstance(value, str) for value in asdict(self).values()):
            raise PortableError("个人设置字段应为字符串。")
        if len(self.model) > 250 or self.model.startswith("-") or not all(c.isprintable() for c in self.model):
            raise PortableError("模型名称无效。")
        if self.mode not in MODES or self.effort not in EFFORTS:
            raise PortableError("执行模式或思考等级无效。")
        if self.screen not in SCREENS or self.display not in DISPLAYS:
            raise PortableError("终端显示模式无效。")
        for proxy in (self.proxy, self.proxy_last):
            if not proxy:
                continue
            try:
                valid = re.fullmatch(r"(?:https?|socks5)://(?:\[[0-9a-fA-F:]+\]|[a-zA-Z0-9.-]+):[0-9]+",
                                     proxy) and urlsplit(proxy).port
            except ValueError:
                valid = False
            if not valid:
                raise PortableError("代理应为 http、https 或 socks5 的 主机:端口。")
        return self

    def with_proxy(self, value):
        # An inactive address is only a menu convenience, never native routing.
        return replace(self, proxy=value, proxy_last="" if value else self.proxy or self.proxy_last)

    @staticmethod
    def check_path(path):
        ordinary(path)
        if path.exists() and not path.is_file():
            raise PortableError("antigravity/home/menu.json 应为普通文件，请检查同名目录。")

    @classmethod
    def inspect(cls, path):
        cls.check_path(path)
        try:
            with path.open(encoding="utf-8-sig") as stream:
                content = json.load(stream)
            prefs = cls(**content).validate()
            # Each successful menu save writes the complete snapshot. Keep old
            # complete profiles; a missing/partial file is not proof of setup.
            return prefs, (set(asdict(prefs)) - {"screen", "proxy_last", "display"}) <= content.keys()
        except FileNotFoundError:
            return cls(), False
        except PermissionError:
            raise UnreadablePreferences("Google 设置暂时无法读取：menu.json 可能正被占用或没有读取权限。"
                                        "请释放文件或检查权限后重试；不会重设设置或清除账号。[AGY-PREFS-IO]") from None
        except (TypeError, UnicodeError, ValueError, RecursionError, PortableError) as exc:
            raise InvalidPreferences("无法读取 antigravity/home/menu.json，请检查个人设置。") from exc

    @classmethod
    def read(cls, path):
        return cls.inspect(path)[0]

    def save(self, path):
        self.validate()
        self.check_path(path)
        handle, name = tempfile.mkstemp(dir=path.parent, prefix=".menu-", suffix=".tmp")
        try:
            with os.fdopen(handle, "w", encoding="utf-8") as stream:
                fields = asdict(self)
                if not self.display:
                    fields.pop("display")
                if not self.proxy_last:
                    fields.pop("proxy_last")
                json.dump(fields, stream, ensure_ascii=False, indent=2)
                stream.write("\n")
            try:
                os.replace(name, path)
            except OSError as exc:
                if isinstance(exc, PermissionError) or getattr(exc, "winerror", None) in (5, 32, 33):
                    raise PortableError("Google 设置暂时无法保存：menu.json 可能正被占用或没有写入权限。"
                                        "原设置未替换；释放文件或检查权限后可在此菜单重试。[AGY-PREFS-SAVE]") from None
                raise
        finally:
            Path(name).unlink(missing_ok=True)


def option_tokens_and_command(args):
    options = []
    index = 0
    while index < len(args):
        arg = args[index]
        if arg == "--":
            break
        if not arg.startswith("-"):
            return options, index
        name, separator, _ = arg.partition("=")
        options.append(arg)
        if not separator and name in VALUE_FLAGS:
            index += 1
        index += 1
    return options, None


def flags_and_command(args):
    options, command = option_tokens_and_command(args)
    return {value.partition("=")[0] for value in options}, command


def requests_headless(args):
    options, _ = option_tokens_and_command(args)
    input_format = ""
    # The scanner recognizes real option boundaries, but keeps separate values
    # opaque. Read the value from argv only for the official stream input flag.
    index = 0
    for token in options:
        name, separator, value = token.partition("=")
        if name in PRINT_FLAGS:
            return True
        end = index + 1
        if not separator and name in VALUE_FLAGS:
            value = args[end] if end < len(args) else ""
            end += 1
        if name == "--input-format":
            input_format = value
        index = end
    return input_format == "stream-json"


def requests_quick_resume(args):
    options, command = option_tokens_and_command(args)
    if command is not None:
        return False
    enabled = False
    for token in options:
        name, separator, value = token.partition("=")
        if name in HELP_FLAGS or name in ("--conversation", "--resume", "-r"):
            return False  # Help or an explicit target owns the launch.
        if name in ("--continue", "-c"):
            if separator and value.casefold() not in ("true", "false"):
                return False  # Leave unfamiliar values to the official parser.
            enabled = not separator or value.casefold() == "true"
    return enabled


def read_only_model_help(args):
    # These exact native help forms need neither a project nor a live account.
    return tuple(args) in {("help",), ("help", "models"), ("models", "--help"), ("models", "-h")}


def read_only_cli_info(args):
    # Exact help forms need neither saved preferences nor a live account.
    return ((len(args) == 1 and args[0] in HELP_FLAGS) or read_only_model_help(args)
            or tuple(args) in {("login", "--help"), ("login", "-h"),
                               ("logout", "--help"), ("logout", "-h")})


def public_changelog(args):
    # Published notes may refresh a cache, but are not workspace work.
    return tuple(args) in {("changelog",), ("changelog", "--help"), ("changelog", "-h")}


def read_only_history(args):
    """Keep the app-profile listing separate from workspace-scoped resumption."""
    if args[:1] != ["conversations"]:
        return False
    if args[1:] in (["--help"], ["-h"]):
        return True
    if args[1:2] != ["list"]:
        return False
    rest = args[2:]
    if rest in (["--help"], ["-h"]):
        return True
    # Same supported list forms as Test-AntigravityNeedsSkillSync in the
    # PowerShell adapter. No maintenance action may borrow the fallback cwd.
    i = 0
    while i < len(rest):
        item = rest[i]
        if re.fullmatch(r"--(?:sort=(?:size|age)|limit=[0-9]+)", item):
            i += 1
            continue
        if i + 1 < len(rest) and (
                item == "--sort" and rest[i + 1] in ("size", "age")
                or item == "--limit" and re.fullmatch(r"[0-9]+", rest[i + 1])):
            i += 2
            continue
        return False
    return True


def session_args(args, prefs, *, interactive_display=False):
    flags, command = flags_and_command(args)
    if command is not None or flags & HELP_FLAGS:
        return list(args)
    prefix = [] if "--sandbox" in flags else ["--sandbox"]
    if interactive_display and "--settings" not in flags and not requests_headless(args):
        # Use the selected official renderer for this session only. Do not
        # edit Google's settings file or promise that one renderer fixes every host.
        prefix.extend(("--settings", json.dumps(display_options(prefs.screen, prefs.display), separators=(",", ":"))))
    for name in ("model", "effort", "mode"):
        option = "--" + name
        if name in ("model", "effort") and flags & {"--model", "--effort"}:
            continue  # Do not mix a CLI override with a saved variant or effort.
        value = getattr(prefs, name)
        if value and option not in flags:
            prefix.extend([option, value])
    return prefix + list(args)


def with_official_provider(args):
    """Force the official account only in this invocation's display settings."""
    output = list(args)
    found = False
    i = 0
    while i < len(output) and output[i].startswith("-") and output[i] != "--":
        name, separator, value = output[i].partition("=")
        if name == "--settings":
            if not separator:
                value = output[i + 1]
            # All caller-supplied snapshots already passed the display-only
            # validator. The launcher owns the account provider override.
            values = json.loads(value)
            values["modelProvider"] = ""
            combined = json.dumps(values, ensure_ascii=True, separators=(",", ":"))
            if separator:
                output[i] = name + "=" + combined
            else:
                output[i + 1] = combined
            found = True
        i += 2 if name in VALUE_FLAGS and not separator else 1
    return output if found else ["--settings", '{"modelProvider":""}', *output]


def interactive_console():
    return all(stream.isatty() for stream in (sys.stdin, sys.stdout, sys.stderr))


class BackToMenu(Exception):
    """User cancelled a wizard step, never an instruction to sign out."""


def menu_key(raw):
    # Fold only the single-key menu alphabet and digits produced by Chinese
    # full-width input. Do not change free text, paths or authentication input.
    return raw.strip().translate(str.maketrans(
        "０１２３４５６７８９ＤｄＩｉＭｍＱｑＲｒＳｓＴｔＷｗ",
        "0123456789DdIiMmQqRrSsTtWw",
    )).lower()


def confirm_account(prompt):
    # Only an explicit single-letter yes confirms these account actions.
    # A Chinese IME may render that same key in full width.
    return input(prompt).strip().lower() in ("y", "ｙ")


def numbered(title, choices, *, default=1):
    print("\n" + title)
    for i, label in enumerate(choices, 1):
        print(f"  {i}) {label}")
    while True:
        key = menu_key(input(f"请选择（回车={default}，0=返回）> ")) or str(default)
        if key == "0":
            raise BackToMenu
        if re.fullmatch(r"[1-9][0-9]{0,2}", key) and int(key) <= len(choices):
            return int(key) - 1
        say("请按编号选择。")


def model_groups(output):
    """Group only confirmed Google slug/display pairs. Never synthesize an ID."""
    # https://antigravity.google/docs/cli/headless/ (agy models, text table).
    # E.g. <slug>-high   <display name> (High). Keep non-tiered rows distinct.
    entries = {}
    for line in output.split("\n"):
        line = re.sub(r"\x1b\[[0-9;]*m", "", line).rstrip("\r")
        match = re.fullmatch(r"[ \t]*([a-z0-9][a-z0-9._-]{0,159})[ \t]+(.{1,120}?) *", line)
        if not match:
            continue
        slug, label = match.groups()
        if (not label.isprintable() or not re.fullmatch(r"[\w ()+.,/&'-]+", label)
                or slug in ("model", "name", "id", "slug", "available", "error", "warning")):
            continue
        if slug in entries and entries[slug] != label:
            return {}
        entries[slug] = label
        if len(entries) > 256:
            return {}
    groups = {}
    for slug, label in entries.items():
        base, dash, level = slug.rpartition("-")
        title, sep, suffix = label.rpartition(" (")
        shown = suffix.casefold()
        # Google calls xhigh "Extra" / "Extra High" in its model UI.
        # Match this label only on a real -xhigh row; never derive a new slug.
        matches_effort = shown == level + ")" or (
            level == "xhigh" and shown in ("extra)", "extra high)", "extra-high)")
        )
        if dash and sep and base and title and level in EFFORTS[1:] and matches_effort:
            key = (base, title)
        else:
            key, level = (slug, label), ""
        groups.setdefault(key, {})[level] = slug
    return groups


def confirmed_model_slug(prefs, groups):
    if any(prefs.model == slug and (not prefs.effort or prefs.effort == level)
           for variants in groups.values() for level, slug in variants.items()):
        return prefs.model
    # Old settings could save the base model and thinking level separately.
    # Use only a matching slug actually advertised at that level, not a
    # constructed ID or a different level on an already qualified model.
    if prefs.model and prefs.effort:
        matches = {variants[prefs.effort] for (base, _), variants in groups.items()
                   if base == prefs.model and prefs.effort in variants}
        if len(matches) == 1:
            return matches.pop()
    return ""


@contextlib.contextmanager
def console_modes(kernel, handles):
    """Go's native TUI needs UTF-8 and VT; -X utf8 covers Python, not its children."""
    from ctypes import wintypes
    # The console is shared with the parent shell. Restore it even on interruption.
    with contextlib.ExitStack() as cleanup:
        # A renderer can leave the shared input caret hidden or restyled if
        # it exits abnormally. Restore what was there, not a global default.
        class CursorInfo(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("visible", wintypes.BOOL)]

        cursor = CursorInfo()
        if kernel.GetConsoleCursorInfo(handles[1], ctypes.byref(cursor)):
            cleanup.callback(kernel.SetConsoleCursorInfo, handles[1], ctypes.byref(cursor))
        vt = True
        for get_page, set_page in ((kernel.GetConsoleCP, kernel.SetConsoleCP),
                                   (kernel.GetConsoleOutputCP, kernel.SetConsoleOutputCP)):
            old = get_page()
            if old and set_page(65001):
                cleanup.callback(set_page, old)
            else:
                vt = False
        for i, handle in enumerate(handles):
            mode = wintypes.DWORD()
            if kernel.GetConsoleMode(handle, ctypes.byref(mode)):
                cleanup.callback(kernel.SetConsoleMode, handle, mode.value)
                # Preserve processed input / echo control during manual authorization.
                if i and not kernel.SetConsoleMode(handle, mode.value | 0x0001 | 0x0004):
                    vt = False
            else:
                vt = False
        if not vt:
            say("此终端不支持完整界面，若出现乱码请在 Windows Terminal 中启动。")
        yield


def classic_console_buffer(*, leave_window_sized=False):
    """Inspect the actual visible Win32 console, not a hidden pseudoconsole."""
    if os.name != "nt":
        return None
    import msvcrt
    from ctypes import wintypes

    class Coord(ctypes.Structure):
        _fields_ = [("x", wintypes.SHORT), ("y", wintypes.SHORT)]

    class Rectangle(ctypes.Structure):
        _fields_ = [(key, wintypes.SHORT) for key in ("left", "top", "right", "bottom")]

    class ScreenInfo(ctypes.Structure):
        _fields_ = [("size", Coord), ("cursor", Coord), ("attributes", wintypes.WORD),
                    ("view", Rectangle), ("max_size", Coord)]

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetConsoleWindow.restype = wintypes.HWND
    hwnd = kernel.GetConsoleWindow()
    if not hwnd:
        return None
    user = ctypes.WinDLL("user32", use_last_error=True)
    user.IsWindowVisible.argtypes = (wintypes.HWND,)
    user.IsWindowVisible.restype = wintypes.BOOL
    if not user.IsWindowVisible(hwnd):
        return None
    # Reopen the current active buffer: a saved stdout handle can still
    # address the main buffer while the alternate remains visible.
    try:
        fd = os.open("CONOUT$", os.O_RDWR | os.O_BINARY)
    except OSError:
        return None
    try:
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(fd))
        info = ScreenInfo()
        if not kernel.GetConsoleScreenBufferInfo(handle, ctypes.byref(info)):
            return None
        dims = (info.size.x, info.size.y, info.view.right - info.view.left + 1,
                info.view.bottom - info.view.top + 1)
        if leave_window_sized and dims[:2] == dims[2:]:
            mode = wintypes.DWORD()
            if kernel.GetConsoleMode(handle, ctypes.byref(mode)) and mode.value & 0x0004:
                os.write(fd, b"\x1b[?1049l")  # restore the main buffer without clearing it
        return dims
    except OSError:
        return None
    finally:
        os.close(fd)


@contextlib.contextmanager
def portable_console():
    if os.name != "nt" or not interactive_console():
        yield
        return
    import msvcrt
    from ctypes import wintypes
    handles = [wintypes.HANDLE(msvcrt.get_osfhandle(s.fileno()))
               for s in (sys.stdin, sys.stdout, sys.stderr)]
    with console_modes(ctypes.WinDLL("kernel32", use_last_error=True), handles):
        yield


@contextlib.contextmanager
def hidden_input():
    # Let agy read the code directly from the native console. Keep input
    # private and restore its previous mode even when agy is terminated.
    import msvcrt
    from ctypes import wintypes

    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    handle = wintypes.HANDLE(msvcrt.get_osfhandle(sys.stdin.fileno()))
    mode = wintypes.DWORD()
    if not kernel.GetConsoleMode(handle, ctypes.byref(mode)) or not kernel.SetConsoleMode(handle, mode.value & ~4):
        raise PortableError("无法关闭输入回显，请使用 Windows 交互终端登录。[AGY-ECHO]")
    try:
        yield
    finally:
        # These buffered events belong to the private authorization step.
        # Drop them before returning to a menu with input echo enabled.
        flush = kernel.FlushConsoleInputBuffer
        flush.argtypes = (wintypes.HANDLE,)
        flush.restype = wintypes.BOOL
        cleared = flush(handle)
        if not cleared:
            # Some launchers inherit a read-only handle to the console input.
            # Reopen that same console device, never a disk file or a pipe.
            with contextlib.suppress(OSError):
                with open("CONIN$", "r+b", buffering=0) as console_input:
                    reopened = wintypes.HANDLE(msvcrt.get_osfhandle(console_input.fileno()))
                    cleared = flush(reopened)
        if not kernel.SetConsoleMode(handle, mode.value):
            raise PortableError("无法恢复输入模式，请重新打开启动器。[AGY-RESTORE]")
        if not cleared:
            # Do not let the provider menu read pending authorization input.
            say("无法确认清除待处理的 Google 授权输入，请关闭此终端窗口后重试。[AGY-AUTH-INPUT]")
            raise SystemExit(2)


def relay_manual_console(command, *, cwd, env, timeout, stream=None):
    """Print the pinned CLI's plain sign-in output without intercepting stdin."""
    stream = sys.stdout if stream is None else stream
    # The original interactive renderer can drop a URL fragment at narrower
    # Windows widths. Ask only the short login subprocess for plain output.
    # stdin still belongs to the real console: the wrapper never reads codes.
    plain = dict(env, TERM="dumb", NO_COLOR="1")
    # Exact final diagnostic verified in the pinned 1.5.29 login command.
    closed_input_line = "Error: login cancelled: no authorization code was entered"
    closed_input = False
    with subprocess.Popen(command, cwd=cwd, env=plain, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, shell=False) as proc:
        broken = []

        def relay():
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            pending = ""
            prefix = ""

            def write(text, final=False):
                nonlocal pending, prefix, closed_input
                text = pending + text
                pending = ""
                if not final and text.endswith("\r"):
                    pending, text = "\r", text[:-1]
                # Normalize CRLF even when a native chunk splits the pair.
                text = text.replace("\r\n", "\n")
                # Retain only a matching prefix of the fixed diagnostic, not
                # the sign-in URL, other output lines or any console input.
                parts = text.split("\n")
                for index, part in enumerate(parts):
                    if prefix is not None:
                        prefix = (prefix + part if len(prefix) + len(part) <= len(closed_input_line)
                                  and closed_input_line.startswith(part, len(prefix)) else None)
                    if final or index < len(parts) - 1:
                        if prefix != "":
                            closed_input = prefix == closed_input_line
                        prefix = ""
                if text:
                    stream.write(text)
                    stream.flush()

            try:
                while chunk := proc.stdout.read1(4096):
                    write(decoder.decode(chunk))
                write(decoder.decode(b"", final=True), final=True)
            except (OSError, ValueError):
                broken.append(True)
                # Authorization cannot finish safely when its prompt is not
                # visible. Stop only this login child rather than holding the
                # Google instance until its full input deadline.
                with contextlib.suppress(OSError):
                    proc.kill()

        pump = threading.Thread(target=relay, name="agy-manual-stdout", daemon=True)
        pump.start()
        try:
            rc = proc.wait(timeout=timeout)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=5)
            pump.join(timeout=5)
        if broken or pump.is_alive():
            raise PortableError("无法完整显示 Google 登录提示，请重新打开便携窗口。[AGY-AUTH-DISPLAY]")
        return 130 if closed_input and rc == 1 else rc


def local_path(base, relative):
    path = PureWindowsPath(relative)
    if not relative or path.anchor or any(
        part == ".." or part.endswith((" ", ".")) or re.search(r'[<>:"|?*\x00-\x1f]', part)
        or re.fullmatch(r"(?:con|prn|aux|nul|com[1-9¹²³]|lpt[1-9¹²³])(?:\..*)?", part, re.I)
        for part in path.parts
    ):
        raise PortableError("请填写 work 下的相对项目目录。")
    target = base.joinpath(*path.parts)
    ordinary(target)
    return target


def project(base, relative, *, create=False):
    target = local_path(base, relative)
    if create:
        target.mkdir(parents=True, exist_ok=True)
        ordinary(target)
    if not target.is_dir():
        raise PortableError("项目目录不存在。")
    return target


def inline_schema(value):
    # agy accepts an inline JSON schema or a path. All file access stays in work.
    raw = value.strip()
    if raw in ("true", "false"):
        return True
    if not raw.startswith("{"):
        return False
    try:
        json.loads(raw)
    except (ValueError, RecursionError):
        raise PortableError("--json-schema 需填写有效的 JSON 或项目内的文件名。") from None
    return True


def inline_settings(value):
    """Validate the official session's display-only overrides."""
    if not value.startswith("{"):
        return False

    def unique_fields(pairs):
        fields = dict(pairs)
        if len(fields) != len(pairs):
            raise ValueError("duplicate setting")
        return fields

    try:
        settings = json.loads(value, object_pairs_hook=unique_fields)
    except (ValueError, RecursionError):
        raise PortableError("--settings 需填写有效的显示设置对象或项目内的文件名。") from None

    # Inline settings are not an auth, tool, retention or permission override.
    choices = {
        "colorScheme": ("light", "dark", "solarized light", "solarized dark",
                        "colorblind-friendly light", "colorblind-friendly dark", "tokyo night",
                        "terminal", "adaptive"),
        "altScreenMode": ("default", "always", "never"),
        "runningLightSpeed": ("fast", "medium", "slow", "off"),
        "verbosity": ("high", "medium", "low"),
    }
    for key, setting in settings.items():
        if key in ("showTips", "showFeedbackSurvey") and isinstance(setting, bool):
            continue
        if key == "usageIndicators" and isinstance(setting, list) and all(
                item in ("context", "quota", "reset") for item in setting):
            continue
        if key in choices and setting in choices[key]:
            continue
        raise PortableError("--settings 仅支持当前版本的界面显示选项。")
    return True


def display_settings_file(path):
    # Compare endpoint metadata before reading. Pass the validated snapshot
    # inline so the native program never reopens an editable settings file.
    def identity(info):
        return (info.st_dev, info.st_ino, info.st_nlink, info.st_size, info.st_mtime_ns)

    def revision(info):
        return (identity(info), info.st_ctime_ns)

    try:
        before = path.lstat()
        if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > DISPLAY_SETTINGS_LIMIT:
            raise PortableError("--settings 须使用不超过 16 KiB 的普通 JSON 文件。")
        with path.open("rb") as source:
            opened = os.fstat(source.fileno())
            # Windows path and descriptor stats can assign different meanings
            # to st_ctime. Compare that timestamp only within the same API.
            if not stat.S_ISREG(opened.st_mode) or identity(opened) != identity(before):
                raise PortableError("--settings 文件已变更，请重新选择。")
            data = source.read(DISPLAY_SETTINGS_LIMIT + 1)
            if (len(data) > DISPLAY_SETTINGS_LIMIT or revision(os.fstat(source.fileno())) != revision(opened)
                    or revision(path.lstat()) != revision(before)):
                raise PortableError("--settings 文件已变更或过大。")
        value = data.decode("utf-8-sig").strip()
    except (OSError, UnicodeError):
        raise PortableError("--settings 文件不可读，须使用 UTF-8 JSON。") from None
    if not inline_settings(value):
        raise PortableError("--settings 文件的顶层须为 JSON 对象。")
    return json.dumps(json.loads(value), ensure_ascii=True, separators=(",", ":"))


def display_with_saved_screen(snapshot, saved_screen, display=""):
    if saved_screen is None:
        return snapshot
    settings = json.loads(snapshot)  # This is already a validated display-only object.
    defaults = display_options(saved_screen, display)
    if defaults.keys() <= settings.keys():
        return snapshot
    for name, value in defaults.items():
        settings.setdefault(name, value)
    return json.dumps(settings, ensure_ascii=True, separators=(",", ":"))


def check_file_options(args, work, *, check_workspace=None, saved_screen=None, display=""):
    """Return approved argv with a fixed snapshot of any display override file."""
    normalized = list(args)
    i = 0
    while i < len(args):
        option_index = i
        arg = args[i]
        i += 1
        if arg == "--":
            break
        name, sep, value = arg.partition("=")
        if (name in ("--no-sandbox", "--dangerously-skip-permissions")
                or (name == "--sandbox" and sep and value.casefold() != "true")):
            raise PortableError("Google 便携入口不允许关闭请求的沙箱或跳过权限确认。[AGY-PERMISSION]")
        if name not in VALUE_FLAGS:
            continue
        if not sep:
            if i == len(args):
                if name in REQUIRED_START_VALUES:
                    raise PortableError(f"{name} 缺少参数。请先补齐再启动 Google CLI。[AGY-OPTION-VALUE]")
                if name not in MANAGED_FLAGS:
                    break
                raise PortableError(f"{name} 缺少参数。")
            value = args[i]
            i += 1
            if name in REQUIRED_START_VALUES - {"--conversation"} and (
                    not value.strip() or value.startswith("-")):
                # A following switch is not a model, effort or mode value.
                # Do not replace the native diagnosis with a sign-in prompt.
                raise PortableError(f"{name} 缺少参数。请先补齐再启动 Google CLI。[AGY-OPTION-VALUE]")
        if name == "--conversation":
            identifier = value.strip()
            if not identifier or identifier.startswith("-"):
                # An empty ID or the next flag is not a request to start/sign in.
                raise PortableError("--conversation 缺少会话 ID。请从本机历史列表复制完整 ID。[AGY-OPTION-VALUE]")
            normalized[option_index if sep else option_index + 1] = name + "=" + identifier if sep else identifier
        if name not in MANAGED_FLAGS:
            continue
        if name == "--project":
            # A Google project name or ID, not a local directory or a change of cwd.
            if not value.strip() or not value.isprintable() or any(c in value for c in "/\\:"):
                raise PortableError("--project 请填写 Google 项目名称或 ID，不是本地路径。")
            continue
        if name == "--settings":
            # Indented JSON pasted from PowerShell is still an inline object.
            # Trim only in this branch; a relative filename is not rewritten.
            inline = value.strip()
            if inline_settings(inline):
                snapshot = display_with_saved_screen(inline, saved_screen, display)
                normalized[option_index if sep else option_index + 1] = name + "=" + snapshot if sep else snapshot
                continue
        if name == "--json-schema" and inline_schema(value):
            continue
        # Account tools can use the base directory when a project moves, but
        # a user's relative file options must never resolve in that fallback.
        if check_workspace is not None:
            check_workspace()
        try:
            if name == "--add-dir":
                for directory in value.split(","):
                    project(work, directory)
            else:
                path = local_path(work, value)
                if not path.parent.is_dir() or (path.exists() and not path.is_file()):
                    raise PortableError("文件位置无效。")
                if name in ("--settings", "--json-schema") and not path.is_file():
                    raise PortableError("指定的文件不存在。")
        except PortableError:
            raise PortableError(f"{name} 请使用当前 work 项目内的相对路径，目录须存在且不能使用链接。") from None
        if name == "--settings":
            snapshot = display_with_saved_screen(display_settings_file(path), saved_screen, display)
            if sep:
                normalized[option_index] = name + "=" + snapshot
            else:
                normalized[option_index + 1] = snapshot
    return normalized


# Public package-manager commands and their mandatory local adapters.
# Editable scripts are checked for presence and type, not vendor hashes.
SHARED_COMMAND_FILES = {
    "tool/antigravity-skills.py",
    "tool/bin/pip.cmd", "tool/bin/pip3.cmd", "tool/bin/portable-python-cli.py",
    "tool/python/Lib/site-packages/pip/__init__.py",
    "tool/python/Lib/site-packages/pip-26.1.2.dist-info/entry_points.txt",
    "tool/python/Lib/site-packages/pip/_internal/cli/main.py",
    "tool/python/Lib/site-packages/pip/_internal/cli/main_parser.py",
    "tool/python/Lib/site-packages/pip/_internal/commands/__init__.py",
    "tool/python/Lib/site-packages/pip/_internal/exceptions.py",
    "tool/node/portable-npm.js", "tool/node/npm.cmd", "tool/node/npx.cmd", "tool/node/corepack.cmd",
    "tool/node/node_modules/corepack/dist/corepack.js", "tool/node/node_modules/corepack/dist/lib/corepack.cjs",
    "tool/node/node_modules/corepack/package.json", "tool/node/node_modules/npm/package.json",
    "tool/node/node_modules/npm/bin/npm-cli.js", "tool/node/node_modules/npm/bin/npx-cli.js",
    "tool/node/node_modules/npm/node_modules/@npmcli/config/lib/index.js",
    "tool/node/node_modules/npm/node_modules/@npmcli/config/lib/definitions/index.js",
}

SHARED_RUNTIMES = {
    "tool/android/platform-tools/adb.exe", "tool/android/platform-tools/AdbWinApi.dll",
    "tool/android/platform-tools/AdbWinUsbApi.dll",
    "tool/node/node.exe", "tool/bin/7z.exe", "tool/bin/7z.dll", "tool/licenses/7zip/LICENSE.txt",
} | {
    "tool/python/" + name for name in """
    python.exe python3.dll python314.dll python314._pth python314.zip
    vcruntime140.dll vcruntime140_1.dll _ctypes.pyd libffi-8.dll libcrypto-3.dll
    _ssl.pyd libssl-3.dll select.pyd _socket.pyd _sqlite3.pyd sqlite3.dll
    Lib/site-packages/pymupdf/_extra.pyd Lib/site-packages/pymupdf/_mupdf.pyd
    Lib/site-packages/pymupdf/mupdfcpp64.dll
    """.split()
} | {
    "tool/python/Lib/site-packages/" + name for name in """
    pymupdf/__init__.py pymupdf/_build.py pymupdf/_wxcolors.py
    pymupdf/extra.py pymupdf/mupdf.py pymupdf/table.py
    pymupdf/utils.py pymupdf4llm/__init__.py pymupdf4llm/helpers/get_text_lines.py
    pymupdf4llm/helpers/multi_column.py pymupdf4llm/helpers/progress.py pymupdf4llm/helpers/pymupdf_rag.py
    pymupdf4llm/helpers/utils.py pymupdf4llm/versions_file.py
    yaml/__init__.py yaml/composer.py yaml/constructor.py yaml/dumper.py yaml/emitter.py
    yaml/error.py yaml/events.py yaml/loader.py yaml/nodes.py yaml/parser.py
    yaml/reader.py yaml/representer.py yaml/resolver.py yaml/scanner.py yaml/serializer.py
    yaml/tokens.py
    """.split()
}


def check_shared_resources(root, env):
    """Read package pins only. No browser, ADB, Node module or download is started."""
    modules = "tool/automation/playwright/node_modules/"
    for key, rel in (("CHROME", "b01/chrome.exe"), ("SKILLS", "home/skills"),
                     ("PLAYWRIGHT", modules + "playwright"), ("ANDROID_TOOLS", "tool/android/platform-tools")):
        path = root / rel
        if Path(env.get("ANTIGRAVITY_PORTABLE_" + key, "")) != path:
            raise PortableError(f"共享资源路径异常 {key}")
        ordinary(path)
        if not (path.is_file() if key == "CHROME" else path.is_dir()):
            raise PortableError(f"共享资源不存在或类型错误 {key}")

    def read_manifest(name):
        path = root / name
        ordinary(path)
        return json.loads(path.read_bytes())

    def required_file(name):
        path = root / name
        ordinary(path)
        if not path.is_file() or path.stat().st_size == 0:
            raise PortableError(f"共享文件缺失或为空：{name}")
        return path

    def verify(name, expected):
        with required_file(name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise PortableError(f"共享文件校验失败：{name}")

    try:
        for name in sorted(SHARED_COMMAND_FILES):
            required_file(name)
        cli = read_manifest("tool/cli-versions.json")
        if cli["schemaVersion"] != 1 or not isinstance(cli["tools"], list):
            raise PortableError("共享命令行工具清单不适用。")
        # Standalone tools, independent of the rg shipped inside the Codex core.
        for tool in ("fd", "rg", "jq"):
            name = f"tool/bin/{tool}.exe"
            pin, = (entry for entry in cli["tools"] if entry["name"] == tool)
            if pin["windows_path"] != name:
                raise PortableError(f"共享命令行工具路径不符：{tool}")
            verify(name, pin["windows_sha256"])
        # File paths come from the launcher, never from editable inventory data.
        runtime = cli["runtime_sha256"]
        if not isinstance(runtime, dict) or runtime.keys() != SHARED_RUNTIMES:
            raise PortableError("共享工具与运行库清单不完整。")
        for name in sorted(SHARED_RUNTIMES):
            verify(name, runtime[name])
        versions = read_manifest("tool/automation/versions.json")
        browser = read_manifest("tool/automation/browser-manifest.json")
        if (browser["schemaVersion"] != 2 or browser["payloadDirectory"] != "b01"
                or not isinstance(browser["browserVersion"], str) or not browser["browserVersion"]
                or not isinstance(browser["revision"], str) or not browser["revision"]
                or browser["browserVersion"] != versions["browser"]["version"]
                or browser["revision"] != versions["browser"]["revision"]):
            raise PortableError("浏览器版本与包内清单不符。")
        for name in ("b01/chrome.exe", "b01/chrome_elf.dll", "b01/chrome.dll",
                     "b01/icudtl.dat", "b01/resources.pak", "b01/v8_context_snapshot.bin"):
            pin = browser["files"][name]
            if type(pin["size"]) is not int or pin["size"] != required_file(name).stat().st_size:
                raise PortableError(f"浏览器文件大小不符：{name}")
            verify(name, pin["sha256"])
        deps = read_manifest("tool/automation/dependency-manifest.json")
        if (not isinstance(versions["playwright"], str) or not versions["playwright"]
                or versions["playwrightMcp"] != versions["playwright"]
                or versions["mcpImplementation"] != "playwright-core"):
            raise PortableError("Playwright 与 MCP 版本不符。")
        for package in ("playwright", "playwright-core"):
            if deps["officialPackages"][package]["version"] != versions["playwright"]:
                raise PortableError("Playwright 版本与包内清单不符。")
            for entry in ("package.json", "index.js"):
                name = modules + package + "/" + entry
                verify(name, deps["files"][name])
                if entry == "package.json" and read_manifest(name)["version"] != versions["playwright"]:
                    raise PortableError("Playwright 安装版本与包内清单不符。")
        # Required during the ordinary require("playwright") import, even with a custom executable.
        name = modules + "playwright-core/browsers.json"
        verify(name, deps["files"][name])
        for entry in ("bootstrap.js", "coreBundle.js", "utilsBundle.js"):
            name = modules + "playwright-core/lib/" + entry
            verify(name, deps["files"][name])
        adb = root / "tool/android/platform-tools/adb.exe"
        ordinary(adb)
        with adb.open("rb") as stream:
            if stream.read(2) != b"MZ":
                raise PortableError("ADB 可执行文件不可用。")
    except (OSError, KeyError, TypeError, ValueError, RecursionError) as exc:
        raise PortableError("共享资源或校验清单缺失、损坏，请重新解压完整便携包。") from exc


def adb_preflight(root, env):
    """Check the adapter layout and pinned binary, never the device or an ADB server."""
    helper = root / "tool/portable-adb.py"
    ordinary(helper)
    if not helper.is_file():
        raise PortableError("缺少 ADB 离线检查脚本。")
    try:
        result = subprocess.run([str(root / "tool/python/python.exe"), "-I", "-B", str(helper), "--check"],
                                cwd=root, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.DEVNULL, timeout=STATUS_SECONDS)
    except (OSError, subprocess.TimeoutExpired):
        raise PortableError("ADB 配置检查无法完成。") from None
    # Both documented returns confirm configuration, but neither permits
    # native launch. A silent zero or an unknown exit is never success.
    blocked = {3: "BLOCKED_PROFILE", 4: "BLOCKED_NATIVE_UNVALIDATED"}.get(result.returncode)
    expected = f"ADB_GUARD={blocked} config=PASS temp=PASS native=NOT_RUN"
    if not blocked or result.stdout.strip() != expected.encode("ascii"):
        raise PortableError("ADB 配置或工具校验失败。")
    return expected


def private_paths(private, session):
    """Expected launcher layout, independent of the environment being tested."""
    home, cache, data = private / "home", private / "cache", private / "appdata"
    directories = {
        "HOME": home, "USERPROFILE": home, "ANTIGRAVITY_PORTABLE_HOME": home,
        "ANDROID_SDK_HOME": home, "ANDROID_USER_HOME": home / ".android",
        "GEMINI_HOME": home / ".gemini", "TEMP": session, "TMP": session, "TMPDIR": session,
        "APPDATA": data / "roaming", "LOCALAPPDATA": data / "local",
        "PROGRAMDATA": data / "program", "ALLUSERSPROFILE": data / "program",
        "XDG_CONFIG_HOME": data / "config", "XDG_DATA_HOME": data / "data",
        "XDG_STATE_HOME": data / "state", "DOTNET_CLI_HOME": data / "dotnet",
        "XDG_CACHE_HOME": cache / "xdg", "NPM_CONFIG_CACHE": cache / "npm",
        "NPM_CONFIG_PREFIX": cache / "npm-prefix", "NPM_CONFIG_STORE_DIR": cache / "pnpm-store",
        "PNPM_STORE_DIR": cache / "pnpm-store", "PNPM_CONFIG_STORE_DIR": cache / "pnpm-store",
        "PYTHONUSERBASE": cache / "python-userbase", "PYTHONPYCACHEPREFIX": cache / "pycache",
        "PIP_CACHE_DIR": cache / "pip", "NODE_COMPILE_CACHE": cache / "node",
        "COREPACK_HOME": cache / "corepack", "PLAYWRIGHT_BROWSERS_PATH": cache / "playwright",
        "PYINSTALLER_CONFIG_DIR": cache / "pyinstaller", "MPLCONFIGDIR": cache / "matplotlib",
        "NUGET_PACKAGES": cache / "nuget", "NUGET_HTTP_CACHE_PATH": cache / "nuget-http",
        "NUGET_PLUGINS_CACHE_PATH": cache / "nuget-plugins", "GRADLE_USER_HOME": cache / "gradle",
    }
    files = {
        "ADB_VENDOR_KEYS": home / ".android/adbkey", "ANDROID_ADB_LOG_PATH": session / "adb.log",
        "NPM_CONFIG_USERCONFIG": home / ".npmrc", "NPM_CONFIG_GLOBALCONFIG": cache / "npm/global.npmrc",
        "NODE_REPL_HISTORY": home / ".node_repl_history", "GIT_CONFIG_GLOBAL": home / ".gitconfig",
    }
    return directories, files


def check_private_paths(private, env):
    # A directory being private is not enough: maintenance only recognizes
    # the appropriate cache layouts and the launcher removes the session tree.
    session = Path(env.get("TEMP", ""))
    if session.parent != private / "tmp" or not re.fullmatch("[0-9a-f]{32}", session.name):
        raise PortableError("TEMP 未指向 Antigravity 独立会话目录。")
    directories, files = private_paths(private, session)
    for key, expected in directories.items():
        if Path(env.get(key, "")) != expected:
            raise PortableError(f"{key} 未指向预期的 Antigravity 专属目录。")
        ordinary(expected)
        if not expected.is_dir():
            raise PortableError(f"{key} 未指向有效的 Antigravity 专属目录。")
    search = [Path(part) for part in env.get("PATH", "").split(os.pathsep)]
    prefix = directories["NPM_CONFIG_PREFIX"]
    if search[-1] != prefix or search.count(prefix) != 1 or private.parent / "cache/npm-prefix" in search:
        raise PortableError("PATH 应在末尾使用 Antigravity 专属 NPM_CONFIG_PREFIX，不得混用 Codex 目录。")
    for key, expected in files.items():
        if Path(env.get(key, "")) != expected:
            raise PortableError(f"{key} 未指向预期的状态文件位置。")
        ordinary(expected)
        if not expected.parent.is_dir() or (expected.exists() and not expected.is_file()):
            raise PortableError(f"{key} 指向无效的状态文件位置。")


class Session:
    def __init__(self, root, home, work, *, recover=False):
        self.root = root
        self.launch_profile = self.launch_proxy = None
        self.managed_menu = False
        self.home = home
        self.base = work
        self.work = work
        self.config = home / "menu.json"
        self.prefs, self.saved = (Preferences(), False) if recover else Preferences.inspect(self.config)
        # None is an invalid file explicitly reopened in G's repair flow.
        self._prefs_seen = None if recover else (self.prefs, self.saved)
        try:
            self.work = project(self.base, self.prefs.workspace)
            self.unavailable = False
        except (PortableError, OSError):
            # A moved or temporarily inaccessible project must not block W or account commands.
            self.unavailable = True
        self.exe = root / "cores/antigravity/agy.exe"
        self.verified = False
        self.explicit_start = False

    def environment(self):
        # The entry point supplies an isolated environment. Ensure that a proxy
        # or an alternate provider from the parent cannot change this profile.
        drop = {"antigravity_portable_proxy_enabled", "http_proxy", "https_proxy", "all_proxy", "no_proxy", "google_application_credentials",
                "google_genai_use_vertexai", "google_cloud_project", "google_cloud_location",
                "cloudsdk_auth_access_token", "google_api_key", "openai_api_key", "anthropic_api_key",
                "google_gemini_base_url", "gemini_api_key", "ps_executionpolicypreference"}
        env = {key: value for key, value in os.environ.items() if key.lower() not in drop}
        env.update(ANTIGRAVITY_PORTABLE_WORK=str(self.work), HOME=str(self.home), USERPROFILE=str(self.home), GEMINI_HOME=str(self.home / ".gemini"),
                   AGY_CLI_FORCE_FILE_TOKEN_STORAGE="1",
                   AGY_CLI_DISABLE_AUTO_UPDATE="true")
        proxy = self.prefs.proxy if self.launch_proxy is None else self.launch_proxy
        if proxy:
            env.update(ANTIGRAVITY_PORTABLE_PROXY_ENABLED="1", HTTP_PROXY=proxy, HTTPS_PROXY=proxy, ALL_PROXY=proxy,
                       NO_PROXY="localhost,127.0.0.1,::1")
        return env

    def prepare(self, *, env=None):
        if self.verified:
            return
        script = self.root / "tool" / "antigravity-core.ps1"
        ordinary(script)
        shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
        command = [str(shell), "-NoLogo", "-NoProfile", "-NonInteractive", "-ExecutionPolicy",
                   "Bypass", "-File", str(script)]
        command.append("-Offline")
        try:
            # This is a noninteractive hash check. Never attach the verifier to
            # the user's terminal or let it consume pending input.
            result = subprocess.run(command, env=self.environment() if env is None else env, cwd=self.root,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=VERIFY_SECONDS)
        except subprocess.TimeoutExpired:
            raise PortableError("Google CLI 离线校验超时，请检查磁盘后重试。") from None
        if result.returncode == 4:
            raise PortableError("Google CLI 校验文件暂时被占用，无法确认完整性。"
                                "请关闭占用程序或稍后重试。[AGY-VERIFY-BUSY]")
        if result.returncode:
            raise PortableError("内置 Google CLI 缺失或校验失败，请重新解压完整便携包。[AGY-VERIFY]")
        ordinary(self.exe)
        if not self.exe.is_file():
            raise PortableError("缺少已校验的 cores/antigravity/agy.exe。")
        self.verified = True

    def require_workspace(self):
        if not self.unavailable:
            try:
                ordinary(self.work)
                if self.work.is_dir():
                    return
            except (PortableError, OSError):
                self.unavailable = True
                raise
        # The directory can move while G is waiting for input. Offer W in
        # that same menu rather than telling users to press a hidden shortcut.
        self.unavailable = True
        raise PortableError("保存的项目不可用，请在菜单按 W 重新选择。")

    def has_local_account_state(self):
        gemini = self.home / ".gemini"
        for stem in GOOGLE_TOKEN_STEMS:
            for suffix in GOOGLE_TOKEN_SUFFIXES:
                slot = gemini / (stem + suffix)
                try:
                    ordinary(slot.parent)
                    info = slot.lstat()
                except FileNotFoundError:
                    continue
                except (OSError, PortableError):
                    return True
                # A zero-byte placeholder cannot contain an account. Any
                # other existing entry is uncertain until native validation.
                if not stat.S_ISREG(info.st_mode) or info.st_size != 0:
                    return True
        return False

    def account_args(self, args):
        flags, position = flags_and_command(args)
        if flags & HELP_FLAGS or read_only_cli_info(args):
            return args
        if position is not None and args[position] not in ("login", "logout", "models"):
            return args
        # A migrated vendor settings file can still select Gemini API mode.
        # Do not load credentials, remove the setting, or modify the profile:
        # the official CLI accepts a per-process override before subcommands.
        path = self.home / ".gemini/antigravity-cli/settings.json"
        try:
            ordinary(path)
            with path.open("rb") as stream:
                raw = stream.read(128 * 1024 + 1)
            if len(raw) > 128 * 1024:
                return args
            saved = json.loads(raw.decode("utf-8-sig"))
        except (OSError, ValueError, RecursionError):
            return args
        return with_official_provider(args) if isinstance(saved, dict) and saved.get("modelProvider") == "gemini" else args

    def native(self, args, *, quiet=False, timeout=None):
        # Account management, version checks, and the official profile-wide
        # read-only list do not require a live project. A resume still does.
        independent = (args[:1] in (["login"], ["logout"]) or
                       (len(args) == 1 and args[0] in HELP_FLAGS) or read_only_model_help(args)
                       or read_only_history(args) or public_changelog(args))
        cwd = self.base if independent else self.work
        if independent:
            ordinary(cwd)
        else:
            self.require_workspace()
        self.prepare()
        kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                  "stderr": subprocess.DEVNULL} if quiet else {}
        env = self.environment()
        env["ANTIGRAVITY_PORTABLE_WORK"] = str(cwd)
        manual_login = args == ["login", "--no-browser"]
        args = isolated_log_args(args, self.root / "antigravity", env)
        # Google 1.6 can spawn a persistent shared server. Managed chats stay
        # in this invocation even if the official profile has it enabled.
        options, position = option_tokens_and_command(args)
        flags = {x.partition("=")[0] for x in options}
        if position is None and not flags & HELP_FLAGS:
            if any(x.startswith("--no-server=") for x in options):
                raise PortableError("便携会话必须在当前窗口独立运行。[AGY-STANDALONE]")
            if "--no-server" not in flags and not (self.launch_profile and "--server" in flags):
                args = ["--no-server", *args]
        command = [str(self.exe), *self.account_args(args)]
        if manual_login and not quiet and interactive_console():
            return relay_manual_console(command, cwd=cwd, env=env, timeout=timeout)
        flags, position = flags_and_command(args)
        # The interactive core owns the same Win32 console and can leave it
        # in raw mode when it exits with an error. Restore the menu's modes
        # before prompting again, not only when the entire adapter exits.
        interactive = (not quiet and position is None and not flags & HELP_FLAGS
                       and not requests_headless(args) and interactive_console())
        with portable_console() if interactive else contextlib.nullcontext():
            caller = classic_console_buffer() if interactive else None
            rc = subprocess.run(command, cwd=cwd, env=env, timeout=timeout,
                                shell=False, **kwargs).returncode
            # A window-sized buffer alone is ambiguous: it may belong to the
            # caller already. Require proven classic-console scrollback before
            # the child and a failed child before attempting the VT leave.
            if rc and caller is not None and caller[1] > caller[3]:
                classic_console_buffer(leave_window_sized=True)
            return rc

    def status(self):
        existing = self.has_local_account_state()
        try:
            rc = self.native(["login", "--status"], quiet=True, timeout=STATUS_SECONDS)
        except (subprocess.TimeoutExpired, OSError):
            return 2
        # The pinned CLI also returns 1 for damaged local credentials. Do not
        # make an existing account reauthorize just because its status was
        # not confirmed. A genuinely empty profile keeps native sign-in.
        if rc == 1 and (existing or self.has_local_account_state()):
            return 2
        return rc if rc in (0, 1) else 2

    def show_status(self):
        rc = self.status()
        say(("Google 官方账号已登录。", "尚未登录 Google 官方账号。", AUTH_STATUS_UNKNOWN)[rc])
        return rc

    def backup_action(self, action):
        # These local actions run under the existing package .antigravity
        # lock; the backup format never becomes a second sign-in provider.
        for relative in ("tool/antigravity/backup.py", "tool/portable-reset.py"):
            path = self.root / relative
            ordinary(path)
            if not path.is_file():
                raise PortableError("便携 Google 备份组件缺失，请重新解压完整包。[AGY-BACKUP-TOOL]")
        self.prepare()
        manifest = self.root / "cores/antigravity/antigravity-core.json"
        location = runpy.run_path(str(self.root / "tool/antigravity/backup.py"))
        component = location["AccountBackup"](self.root)
        try:
            version = json.loads(manifest.read_text(encoding="utf-8"))["version"]
            if action == "export":
                component.export(version, self.status)
                say("已保存加密备份：data/antigravity/auth/auth-google-antigravity.dat。只私下保存，不要上传。")
                return 0
            component.restore(version, self.status)
        except location["BackupError"] as exc:
            say(str(exc))
            return 2
        except (OSError, ValueError, KeyError, component.fs["Stop"]):
            say("无法安全完成 Google 登录备份操作。请检查包内权限及文件状态。[AGY-BACKUP-IO]")
            return 2
        if self.status() == 0:
            say("已还原，Google 官方登录状态已确认。")
            return 0
        say("备份文件已还原，但官方登录状态未确认；必要时从 Google 菜单手动登录。"
            "[AGY-BACKUP-STATUS]")
        return 2

    def backup_menu(self):
        print("\nGoogle 登录备份（Windows 同一用户）")
        print("  [1] 备份当前 Google 登录")
        print("  [2] 从 data/antigravity/auth/auth-google-antigravity.dat 还原到未登录的新包")
        print("  [0] 返回")
        choice = menu_key(input("选择 > "))
        if choice in ("1", "2"):
            self.backup_action("export" if choice == "1" else "restore")

    def login(self, *, switch=False):
        if not interactive_console():
            say("Google 手动登录需要交互终端；请直接打开便携启动器，不能重定向输入或输出。[AGY-TTY]")
            return 2
        self.prepare()
        while True:
            try:
                with hidden_input():
                    # Do not sign out if this terminal cannot accept private input.
                    # Retrying authorization must never sign out a second time.
                    if switch:
                        if self.logout() != 0:
                            return 2
                        switch = False
                    say("复制下方完整网址，在你自己的浏览器打开。按 Google 提示粘贴授权码，"
                        "或在官方明确提示时粘贴完整回调网址。")
                    say("粘贴时此窗口不回显字符，粘贴一次后按 Enter；不要把授权内容发给别人。"
                        "10 分钟后超时，按 Ctrl+C 取消。")
                    say("在 Windows 终端也可按 Ctrl+Z，再按 Enter 取消并返回，不用关闭窗口。")
                    rc = self.native(["login", "--no-browser"], timeout=LOGIN_SECONDS)
            except subprocess.TimeoutExpired:
                say("本次授权已超时。")
            except KeyboardInterrupt:
                self.explicit_start = True
                say("\n已取消 Google 登录。[AGY-AUTH-CANCEL]")
                return 130
            else:
                if rc == 0:
                    # If the native exchange succeeded, do not offer another
                    # authorization immediately when the file/status check is
                    # inconclusive. Leave the original credential state alone.
                    status = self.status()
                    if status == 0:
                        say("Google 官方账号已登录。")
                        return 0
                    self.explicit_start = True
                    say("Google 登录程序已完成，但未能确认此便携目录中的登录状态。"
                        "请先回到菜单查看登录状态；不会自动重试授权或退出账号。[AGY-AUTH-STATE]")
                    return 2
                if rc in (130, 0xC000013A, -1073741510):
                    self.explicit_start = True
                    say("已取消 Google 登录。[AGY-AUTH-CANCEL]")
                    return 130
                say(f"Google 登录程序未完成（代码 {rc}），请查看上方官方提示。[AGY-AUTH-EXIT]")
            try:
                retry = menu_key(input("[R] 重新获取授权网址 / Enter 返回 > "))
            except EOFError:
                retry = ""
            if retry != "r":
                # Input submitted to the native prompt can leave another
                # Enter behind. Returning after failure must not start over.
                self.explicit_start = True
                return 1

    def logout(self):
        try:
            rc = self.native(["logout"], quiet=True, timeout=STATUS_SECONDS)
        except subprocess.TimeoutExpired:
            rc = 2
        if rc == 0 and self.status() == 1:
            say("已退出 Google 账号。")
            return 0
        say("无法确认已退出 Google 账号，请检查登录状态后重试。")
        return 2

    def authorized(self, interactive):
        # A removed saved directory cannot be repaired by logging in. Explicit
        # account management is still available via the base work directory.
        self.require_workspace()
        return self.authorized_account(interactive)

    def authorized_account(self, interactive):
        status = self.status()
        if status == 1 and interactive:
            return self.login()
        if status:
            say("尚未登录，请在 Antigravity 菜单中登录 Google。" if status == 1 else AUTH_STATUS_UNKNOWN)
        return status

    def known_empty_history(self):
        # The pinned read-only list is local to this portable profile. Read
        # at most one row; never relay titles or infer emptiness from an error.
        self.prepare()
        env = dict(self.environment(), TERM="dumb", NO_COLOR="1", ANTIGRAVITY_PORTABLE_WORK=str(self.base))
        try:
            argv = isolated_log_args(["conversations", "list", "--limit", "1"], self.root / "antigravity", env)
            result = subprocess.run([str(self.exe), *argv],
                                    cwd=self.base, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return False
        return (result.returncode == 0 and not result.stderr.strip()
                and result.stdout.strip() == b"No saved conversations found.")

    def stop_empty_resume(self, args):
        if not requests_quick_resume(args):
            return False
        self.require_workspace()
        if not self.known_empty_history():
            return False
        say("本机没有可继续的 Google 会话，请选择新会话。[AGY-RESUME-EMPTY]")
        return True

    def dispatch(self, args):
        if args == ["--antigravity-check"]:
            return self.check()
        if len(args) == 1 and args[0] in GOOGLE_BACKUP_ACTIONS:
            return self.backup_action(GOOGLE_BACKUP_ACTIONS[args[0]])
        if args[0].startswith(("--antigravity-", "--gp-")):
            raise PortableError("未知 Antigravity 启动选项。")
        flags, position = flags_and_command(args)
        # A prompt value of "-h" is not help. Print and redirected commands
        # never request automatic sign-in or the saved terminal renderer.
        interactive = (position is None and not flags & HELP_FLAGS
                       and not requests_headless(args) and interactive_console())
        saved_screen = self.prefs.screen if interactive and self.saved else None
        args = check_file_options(args, self.work, check_workspace=self.require_workspace,
                                  saved_screen=saved_screen, display=self.prefs.display)
        cmd = args[position] if position is not None else ""
        if cmd == "server" or flags & {"--server", "--hub", "--hub-port"}:
            raise PortableError("便携包只在当前窗口运行，不启用 Google 后台服务或网页模式。[AGY-STANDALONE]")
        if cmd in ("install", "update"):
            raise PortableError("此便携包使用固定版本，请通过便携包更新程序。")
        if cmd in ("login", "logout"):
            if position != 0:
                raise PortableError("请直接使用 login、login --status 或 logout。")
            if args[1:] in (["--help"], ["-h"]):
                return self.native(args)
            if cmd == "logout" and len(args) == 1:
                return self.logout()
            if cmd == "login":
                if args[1:] == ["--status"]:
                    return self.show_status()
                if args[1:] in ([], ["--no-browser"]):
                    return self.login()
            raise PortableError("支持 login、login --no-browser、login --status 和 logout。")
        local = cmd in ("help", "changelog", "conversations")
        command_help = position == 0 and args[1:] in (["--help"], ["-h"])
        prefs = self.prefs
        if not local and not flags & HELP_FLAGS and not command_help:
            if self.stop_empty_resume(args):
                return 2
            rc = self.authorized(interactive)
            if rc:
                return rc
            # Every direct task that inherits a saved model follows the same
            # catalog rules as the menu, including redirected/print tasks.
            # Never query for a user-supplied model or effort override.
            if position is None and not flags & {"--model", "--effort"}:
                prefs = self.confirmed_model_preferences()
        return self.native(session_args(args, prefs, interactive_display=interactive and self.saved))

    def check(self, *, settings_available=True):
        """Offline diagnostics never starts agy or accesses an account."""
        self.verified = False
        workspace_ok = False
        if settings_available:
            try:
                self.require_workspace()
                workspace_ok = True
            except (PortableError, OSError):
                say("保存的项目不可用，请在菜单按 W 重新选择。本次仅检查便携组件。")
        # The offline check has no project I/O. Use the verified package
        # work root for all verifier subprocesses even when the project moves.
        ordinary(self.base)
        if not self.base.is_dir():
            raise PortableError("便携包 work 目录不可用，无法安全检查。")
        env = self.environment()
        env["ANTIGRAVITY_PORTABLE_WORK"] = str(self.base)
        if any(key.upper().startswith("CODEX_") for key in env):
            raise PortableError("Antigravity 子进程仍含 Codex 专属环境变量。")
        ordinary(self.exe)
        if not self.exe.is_file():
            raise PortableError("缺少内置 cores/antigravity/agy.exe，请重新解压完整便携包。")
        check_private_paths(self.root / "antigravity", env)
        required = {
            "AGY_CLI_DISABLE_AUTO_UPDATE": "true", "AGY_CLI_FORCE_FILE_TOKEN_STORAGE": "1",
            "PLAYWRIGHT_SKIP_BROWSER_DOWNLOAD": "1", "NPM_CONFIG_UPDATE_NOTIFIER": "false",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1", "COREPACK_ENV_FILE": "0",
            "GIT_TERMINAL_PROMPT": "0", "DOTNET_CLI_TELEMETRY_OPTOUT": "1",
            "GIT_CONFIG_NOSYSTEM": "1", "PIP_CONFIG_FILE": "nul", "PYTHONUTF8": "1",
            "PYTHONNOUSERSITE": "1", "PYTHONDONTWRITEBYTECODE": "1",
            "GIT_CEILING_DIRECTORIES": str(self.root), "ANTIGRAVITY_PORTABLE_ROOT": str(self.root),
            "ANTIGRAVITY_PORTABLE_WORK": str(self.base),
        }
        for key, expected in required.items():
            if env.get(key) != expected:
                raise PortableError(f"{key} 设置异常。")
        check_shared_resources(self.root, env)
        for program, expected in (("python.exe", self.root / "tool/python/python.exe"),
                                  ("node.exe", self.root / "tool/node/node.exe")):
            ordinary(expected)
            found = shutil.which(program, path=env["PATH"])
            if not found or Path(found) != expected:
                raise PortableError(f"{program} 未解析至包内工具。")
            try:
                result = subprocess.run([str(expected), "--version"], cwd=self.base, env=env,
                                        stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                        stderr=subprocess.DEVNULL, timeout=STATUS_SECONDS)
            except subprocess.TimeoutExpired:
                raise PortableError(f"{program} 版本检查超时。") from None
            if result.returncode:
                raise PortableError(f"{program} 版本检查失败。")
        # Check the helper only after its pinned imports are known good.
        try:
            probe = subprocess.run([str(self.root / "tool/python/python.exe"), "-I", "-B", "-X", "utf8",
                                    str(self.root / "tool/antigravity-skills.py"), str(self.home), "--check"],
                                   cwd=self.base, env=env, stdin=subprocess.DEVNULL, timeout=VERIFY_SECONDS)
        except subprocess.TimeoutExpired:
            raise PortableError("共享技能检查超时。") from None
        if probe.returncode:
            raise PortableError("共享技能检查失败，请检查技能源和 Google 指引状态。")
        print("PDF_CPP_RUNTIME=MSVCP140_NOT_PINNED")
        print("PDF 转换依赖 MSVCP140.dll，本包没有固定该文件。未验证本机能否加载。")
        print(adb_preflight(self.root, env))
        self.prepare(env=env)
        print("cores/antigravity/agy.exe 官方摘要已校验。")
        print("Antigravity 专属目录、工具变量、共享资源及 Python 和 Node 离线检查通过。")
        if not settings_available:
            print("ANTIGRAVITY_OFFLINE_CHECK=PREFERENCES_UNAVAILABLE", flush=True)
            return 2
        if not workspace_ok:
            print("ANTIGRAVITY_OFFLINE_CHECK=WORKSPACE_UNAVAILABLE", flush=True)
            return 2
        print("ANTIGRAVITY_OFFLINE_CHECK=OK", flush=True)
        return 0

    def proxy_choice(self):
        old = self.prefs.proxy or self.prefs.proxy_last
        labels = ["关闭", "开启本机代理（默认 127.0.0.1:1080，可修改）"]
        if old:
            labels.append("使用上次的代理：" + old)
        choice = numbered("本地代理（仅 Google CLI 和支持代理的子进程）", labels,
                          default=3 if self.prefs.proxy else 1)
        if choice != 1:
            return old if choice == 2 else ""
        while True:
            value = input("端口或完整代理地址（回车=http://127.0.0.1:1080，0=返回）> ").strip() or "1080"
            # Fold only a bare IME-entered port (or the cancel key), not URLs.
            if re.fullmatch(r"[0-9０-９]{1,5}", value):
                value = menu_key(value)
            if value == "0":
                raise BackToMenu
            if re.fullmatch("[0-9]{1,5}", value):
                value = "http://127.0.0.1:" + value
            elif "://" not in value:
                value = "http://" + value
            try:
                return Preferences(proxy=value).validate().proxy
            except PortableError:
                say("请输入 1 到 65535 的端口或 http、https、socks5 地址，不要带账号密码。")

    def available_models(self):
        # The available slugs belong to the Google account, not to a project.
        # Use the same package work root as the short account commands, even
        # when the saved project has moved. Actual sessions still require it.
        ordinary(self.base)
        self.prepare()
        env = dict(self.environment(), NO_COLOR="1", TERM="dumb", ANTIGRAVITY_PORTABLE_WORK=str(self.base))
        # Use the bundled CLI's public listing, not a prompt, private API or key.
        # Never print/store raw output, URLs, or diagnostics from this query.
        try:
            argv = isolated_log_args(["models"], self.root / "antigravity", env)
            result = subprocess.run([str(self.exe), *self.account_args(argv)], cwd=self.base, env=env,
                                    stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, timeout=STATUS_SECONDS)
            if result.returncode == 0 and len(result.stdout) <= 128 * 1024:
                return model_groups(result.stdout.decode("utf-8-sig"))
        except (OSError, subprocess.TimeoutExpired, UnicodeError):
            pass
        return {}

    def model_choice(self):
        print("\n正在查询 Google 官方模型列表…", flush=True)
        groups = self.available_models()
        if not groups:
            say("暂时无法读取官方模型列表，未更改已保存的模型和思考强度。")
            numbered("模型与思考强度", ["主动切回官方设置（可在会话内用 /model 或 /effort 选择）"], default=0)
            return ""
        names = [label for _, label in groups]
        remembered = bool(self.prefs.model or self.prefs.effort)
        if remembered:
            print("回车保留当前选择；如需恢复官方设置，请选 1。")
        selected = numbered("模型（来源：Google 官方 agy models）",
                            ["沿用官方设置"] + names, default=0 if remembered else 1)
        if not selected:
            return ""
        variants = list(groups.values())[selected - 1]
        if len(variants) == 1:
            level, slug = next(iter(variants.items()))
            if level:
                print(f"思考强度：{level}（该模型仅列出此档）")
            return slug
        levels = [key for key in EFFORTS if key in variants]
        labels = {"": "官方默认", "none": "关闭", "low": "较快", "medium": "中等",
                  "high": "高", "xhigh": "很高", "max": "最高"}
        saved_model = confirmed_model_slug(self.prefs, groups)
        default = next((i for i, level in enumerate(levels, 1) if variants[level] == saved_model), 1)
        effort = numbered("思考强度（" + names[selected - 1] + "）",
                          [labels[key] + (f" ({key})" if key else "") for key in levels], default=default)
        # Pass only the advertised slug: pairing a qualified slug with another
        # --effort could cause an unsupported or conflicting request on restart.
        return variants[levels[effort]]

    def execution_mode(self):
        return MODES[numbered("执行模式（始终请求官方终端沙箱）", [
            "沿用 Google 官方设置",
            "仅规划 (plan)",
            "自动接受工作区编辑 (accept-edits)",
            "自动模式 (auto，需账号和系统支持，可能自动批准操作)",
        ], default=MODES.index(self.prefs.mode) + 1)]

    def confirm_start_settings(self):
        # The short credential status and models queries are separate from the
        # interactive core; a saved settings snapshot and a valid account are
        # independent checks. A concurrent edit must not start with stale data.
        try:
            current, complete = Preferences.inspect(self.config)
        except UnreadablePreferences as exc:
            # Keep the confirmed snapshot for a later retry after the file is released.
            say(str(exc))
            return False
        except InvalidPreferences:
            self.saved = False
            say("Google 设置无法读取。请先按 G 选择并保存；不会清除账号凭证。")
            return False
        if not self.saved or not complete or self.prefs != current:
            say("尚无已确认的 Google 设置，或文件已变更。请按 G 保存（可按 D 保存全部默认值）。")
            return False
        return True

    def confirmed_model_preferences(self):
        prefs = self.prefs
        if self.launch_profile:
            cfg, _ = self.launch_profile
            start = cfg["start"]
            prefs = replace(prefs, model=start["model"] or prefs.model,
                            effort=start["effort"] or ("" if start["model"] else prefs.effort),
                            screen=cfg["display"]["screen"] or prefs.screen,
                            display=cfg["display"]["display"] or prefs.display)
            prefs.validate()
        if prefs.model or prefs.effort:
            # Old versions let users type arbitrary names/effort pairs. Never
            # replay one blindly after a restart, plan change or account switch.
            available = self.available_models()
            model = confirmed_model_slug(prefs, available)
            if not model:
                say("未能确认原模型及思考强度，本次沿用 Google 设置。可用 /model 选择。")
            prefs = replace(prefs, model=model, effort="")
        return prefs

    def prepare_menu_skills(self):
        """Use the same packaged helper, only when a menu is about to start work."""
        helper = self.root / "tool/antigravity-skills.py"
        python = self.root / "tool/python/python.exe"
        ordinary(helper)
        ordinary(python)
        if not helper.is_file() or not python.is_file():
            raise PortableError("缺少便携技能组件，请重新解压完整便携包。[AGY-SKILLS-START]")
        # The helper receives the original, already isolated adapter environment,
        # not model/proxy overrides. Do not let it read menu or login input.
        try:
            result = subprocess.run([str(python), "-I", "-B", "-X", "utf8", str(helper), str(self.home)],
                                    cwd=self.root, stdin=subprocess.DEVNULL, timeout=VERIFY_SECONDS,
                                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except subprocess.TimeoutExpired:
            raise PortableError("同步共享技能超时，Google 会话未启动；处理后可在此菜单重试。[AGY-SKILLS-START]") from None
        if result.returncode:
            raise PortableError("无法同步共享技能，Google 会话未启动；处理后可在此菜单重试。[AGY-SKILLS-START]")

    def quick_start(self, requested=None):
        """Only interactive launches can choose the unconfined preset."""
        reader = self.root / "system/preferences.py"
        ordinary(reader)
        settings = runpy.run_path(str(reader))
        try:
            cfg = settings["load"]("antigravity", self.root)
            network = settings["load"]("network", self.root)["proxy"]
            start = cfg["start"]
            if start["workspace"]:
                self.work = project(self.base, start["workspace"])
                self.unavailable = False
            self.require_workspace()
            if not self.saved:
                say("首次使用，自动保存本机默认设置。按 G 可管理账号、模型和历史。")
                self.save(self.prefs)
            if requested is None:
                action = numbered("Google Antigravity", ["新会话", "继续上次", "历史与账号管理"])
                if action == 2:
                    return self.menu()
                requested = ["--continue"] if action else []
            mode = numbered("运行模式", ["安全 · 规划及审批", "智能 · 工作区编辑与沙箱命令",
                                         "YOLO · 关闭沙箱和常规审批"],
                            default=1 if start["mode"] == "safe" else 2)
            self.launch_proxy = ""
            if numbered("本次网络", ["直连", "启用代理"]):
                port = network["port"]
                if not port:
                    raw = menu_key(input("首次启用，代理端口（回车 10808，0 返回）> ")) or "10808"
                    if raw == "0":
                        raise BackToMenu
                    if not re.fullmatch("[0-9]{1,5}", raw):
                        raise PortableError("端口应为 1 到 65535。")
                    port = int(raw)
                self.launch_proxy = settings["connect"]("antigravity", port, self.root)["url"]
                say("代理 " + self.launch_proxy)
            self.launch_profile = (cfg, mode)
            if mode == 1:
                say("智能模式请求 Windows 沙箱。系统不支持时命令回退到人工审批。")
            result = self.start(requested)
            return result if result is not None else BACK
        except BackToMenu:
            return BACK
        except ValueError as exc:
            raise PortableError(str(exc)) from None
        finally:
            self.launch_proxy = None
            self.launch_profile = None

    def launch_arguments(self, args, prefs):
        if not self.launch_profile:
            return session_args(args, prefs, interactive_display=interactive_console())
        cfg, mode = self.launch_profile
        options = display_options(prefs.screen, prefs.display)
        options.update(toolPermission=("request-review", "proceed-in-sandbox", "always-proceed")[mode],
                       enableTerminalSandbox=mode != 2, allowNonWorkspaceAccess=mode == 2, agentViewOnStart=False,
                       sharedServer="attach" if cfg["advanced"]["shared_server"] else "off")
        # Never inherit Google's native auto mode, which permits some external writes.
        options["agentMode"] = ("plan", "accept-edits", "")[mode]
        argv = session_args(args, replace(prefs, mode=""))
        if mode == 2:
            argv.remove("--sandbox")
            argv.insert(0, "--dangerously-skip-permissions")
        if cfg["advanced"]["remote_control"]:
            say("本次使用配置文件显式开启的 Google 远程控制。")
            argv.insert(0, "--remote-control")
        if cfg["advanced"]["shared_server"]:
            argv.insert(0, "--server")
        return ["--settings", json.dumps(options, separators=(",", ":")), *argv]

    def start(self, args):
        if self.managed_menu and self.launch_profile is None:
            return self.quick_start(args)
        if not self.confirm_start_settings():
            return None
        self.require_workspace()
        args = check_file_options(args, self.work, check_workspace=self.require_workspace)
        if self.stop_empty_resume(args):
            return None
        self.prepare_menu_skills()
        status = self.authorized(True)
        if status != 0:
            if status not in (2, 130):
                say("登录未完成，请先查看上方 Google 提示。若授权网页打不开或提示连接失败，"
                    "再到主菜单 G → 1 检查本地代理。")
            return None
        prefs = self.confirmed_model_preferences()
        if not self.confirm_start_settings():
            return None
        rc = self.native(self.launch_arguments(args, prefs))
        if rc not in (0, 130, 0xC000013A, -1073741510):
            say(f"Google CLI 已退出（代码 {rc}）。可重新选择模型或修改代理后重试。")
            return None
        return 0

    def choose_workspace(self):
        entry = input("work 下的项目目录（回车选 work，Q 取消，缺少时创建）> ").strip()
        if menu_key(entry) == "q":
            return
        name = entry or "."
        # Do not create a directory for a choice made against stale settings.
        self.require_current_preferences()
        destination = project(self.base, name, create=True)
        self.save(replace(self.prefs, workspace=name))
        self.work = destination
        self.unavailable = False

    def guided(self, *, settings=False):
        print("\n========== Google Antigravity CLI ==========")
        if not settings and not self.saved:
            say("请先按 G 配置并保存 Google 设置（可以全用默认值，不需要逐项设置）。")
            return BACK
        # G must keep its own numbering even after a project moves: in the
        # advanced menu, [4] means "sign in" rather than "more".
        if self.unavailable and not settings:
            say("原工作目录已移动或不可用。请在 AI 选择菜单按 G，再按 W 重新选择；账号凭证不变。[AGY-WORK-RESELECT]")
            return BACK
        while True:
            self.verified = False
            action = ""
            if settings:
                print("\nGoogle 设置")
                print("  [1] 账号维护用本地代理：" + (self.prefs.proxy or "关闭"))
                print("  [2] 模型与思考强度：" + (self.prefs.model or "沿用官方设置"))
                if self.prefs.model or self.prefs.effort:
                    print("  [M] 只恢复官方默认模型与思考强度（无需登录）")
                if not self.managed_menu:
                    print("  [3] 执行模式：" + (self.prefs.mode or "沿用官方设置"))
                else:
                    print("  [3] 启动会话并选择运行模式")
                print("  [4] 更多：历史、账号、登录备份、终端显示、工作目录、离线检查")
                if self.unavailable:
                    print("  [W] 原工作目录已移动或不可用，请重新选择")
                print("  [D] 保存默认设置（保留代理和工作目录）")
                print("  [0] 返回 AI 选择菜单")
                prompt = "请选择（回车=开始会话）> " if self.saved else "请先保存设置（D=保存默认）> "
                if self.saved and self.explicit_start:
                    # A held Enter used to submit the native sign-in input
                    # must not trigger a second challenge in this menu.
                    prompt = "请选择（S=重新开始会话）> "
                action = menu_key(input(prompt))
                while self.saved and self.explicit_start and not action:
                    action = menu_key(input(prompt))
            settings = True
            try:
                if not action or (action == "s" and self.saved and self.explicit_start):
                    self.explicit_start = False
                    result = self.start([])
                    if result is not None:
                        return result
                elif action == "d":
                    self.save(Preferences(proxy=self.prefs.proxy, workspace=self.prefs.workspace,
                                          screen=self.prefs.screen, display=self.prefs.display, proxy_last=self.prefs.proxy_last))
                elif action == "m" and (self.prefs.model or self.prefs.effort):
                    self.save(replace(self.prefs, model="", effort=""))
                elif action == "1":
                    self.save(self.prefs.with_proxy(self.proxy_choice()))
                elif action == "2":
                    if self.authorized_account(True) == 0:
                        self.save(replace(self.prefs, model=self.model_choice(), effort=""))
                elif action == "3":
                    if self.managed_menu:
                        return self.quick_start([])
                    mode = self.execution_mode()
                    if self.saved and mode == self.prefs.mode:
                        say("已保留当前执行模式。")
                    else:
                        self.save(replace(self.prefs, mode=mode))
                elif action == "4":
                    return self.menu()
                elif action == "w" and self.unavailable:
                    self.choose_workspace()
                elif action in ("0", "q"):
                    return BACK if action == "0" else 0
                else:
                    say("请按编号选择。")
            except BackToMenu:
                continue
            except PortableError as exc:
                say(str(exc))
            except OSError:
                say("无法启动 Google CLI 或保存设置，请检查便携目录。")

    def menu(self):
        while True:
            prefs = self.prefs
            print("\n========== Google Antigravity CLI ==========")
            print("  [1] 新会话")
            print("  [2] 继续上次")
            print("  [3] 历史会话（也可在官方界面用 /resume 选择）")
            print("  [4] 手动登录 Google")
            print("  [5] 查看登录状态")
            print("  [6] 切换账号")
            print("  [7] 退出账号")
            print("  [B] 登录备份／还原")
            if not interactive_console():  # preserve scripted menu shortcuts
                print("  [8] 模型与思考强度")
                print("  [9] 网络代理：" + (prefs.proxy or "关闭"))
            print("  [W] 工作目录：" + (f"work/{prefs.workspace}" if prefs.workspace != "." else "work"))
            print("  [I] 离线检查")
            print("  [T] 终端显示：" + SCREENS[prefs.screen])
            print("  [U] 用量与输出：" + DISPLAYS[prefs.display])
            print("  [0] 返回 AI 选择菜单")
            print("  [Q] 退出")
            if self.unavailable:
                say("原工作目录已移动或不可用，请按 W 重新选择。")
            prompt = "选择（1=新会话，2=继续上次）> " if self.explicit_start else "选择 [1] > "
            action = menu_key(input(prompt))
            while self.explicit_start and not action:
                action = menu_key(input(prompt))
            # Reuse one core check within an action, not across time spent at the menu.
            self.verified = False
            try:
                if action in ("", "1", "2"):
                    self.explicit_start = False
                    argv = ["--continue"] if action == "2" else []
                    if not interactive_console():
                        if self.confirm_start_settings():
                            self.require_workspace()
                            if self.stop_empty_resume(argv):
                                continue
                            self.prepare_menu_skills()
                            if self.authorized(False) == 0:
                                return self.native(session_args(argv, prefs))
                    else:
                        result = self.start(argv)
                        if result is not None:
                            return result
                elif action == "3":
                    # The native list reports an empty profile with exit 0.
                    # Do not ask the user for an ID when there is none to copy.
                    if self.known_empty_history():
                        say("本机没有保存的 Google 会话。[AGY-HISTORY-EMPTY]")
                        continue
                    if self.native(["conversations", "list"]) == 0:
                        # Showing local IDs still helps after a move. Don't
                        # invite a resume until the user has reselected work.
                        self.require_workspace()
                        session_id = input("要继续的会话 ID（回车返回）> ").strip()
                        if session_id:
                            result = self.start(["--conversation", session_id])
                            if result is not None:
                                return result
                elif action == "4":
                    self.login()
                elif action == "5":
                    self.show_status()
                elif action == "6":
                    if confirm_account("先退出原账号再手动登录，取消登录不会恢复原账号。确认切换？ [y/N] > "):
                        self.login(switch=True)
                elif action == "7":
                    if confirm_account("退出当前 Google 账号？ [y/N] > "):
                        self.logout()
                elif action == "b":
                    self.backup_menu()
                elif action == "8":
                    if self.authorized_account(True) == 0:
                        self.save(replace(prefs, model=self.model_choice(), effort=""))
                elif action == "9":
                    self.save(prefs.with_proxy(self.proxy_choice()))
                elif action == "w":
                    self.choose_workspace()
                elif action == "i":
                    self.check()
                elif action == "u":
                    modes = list(DISPLAYS)
                    choice = numbered("用量与输出（仅下次交互会话生效，指标取决于账号支持）",
                                      list(DISPLAYS.values()), default=modes.index(prefs.display) + 1)
                    self.save(replace(prefs, display=modes[choice]))
                elif action == "t":
                    print("如果小窗口出现重影，可切换显示方式。仅下次启动生效，不影响账号和颜色。")
                    modes = list(SCREENS)
                    choice = numbered("Google 官方终端显示方式", list(SCREENS.values()),
                                      default=modes.index(prefs.screen) + 1)
                    self.save(replace(prefs, screen=modes[choice]))
                elif action in ("0", "q"):
                    return BACK if action == "0" else 0
                else:
                    say("请输入菜单中的选项。")
            except BackToMenu:
                continue
            except PortableError as exc:
                say(str(exc))
            except OSError:
                say("系统调用失败，请检查便携包后重试。")

    def require_current_preferences(self):
        # The wrapper lock excludes another launcher, not an editor changing
        # the file while we wait for a menu choice. Do not overwrite fields
        # from a newer snapshot that the user did not see when choosing.
        try:
            current = Preferences.inspect(self.config)
        except InvalidPreferences:
            current = None
        if current != self._prefs_seen:
            raise PortableError("Google 设置文件已在外部变更，本次未保存。"
                                "请返回 AI 选择菜单，再重新按 G 修改。[AGY-PREFS-CHANGED]")

    def save(self, prefs):
        self.require_current_preferences()
        prefs.save(self.config)
        self.prefs = prefs
        self.saved = True
        self._prefs_seen = (prefs, True)
        say("已保存设置。")


def isolated_log_args(args, private, env):
    flags, command = flags_and_command(args)
    if flags & HELP_FLAGS or "--log-file" in flags:
        return args
    if (command is not None and args[-1] in ("--help", "-h")
            and (len(args) == command + 2 or args[command:-1] == ["conversations", "list"])):
        return args
    # The default native log can give the same dated log a second NTFS name.
    # Apply the documented override to standalone and short-lived commands
    # too (including login/status, models and the local history probe).
    # PowerShell owns and removes only this one session directory on exit.
    session = Path(env.get("TEMP", ""))
    if session.parent != private / "tmp" or not re.fullmatch(r"[a-f0-9]{32}", session.name):
        raise PortableError("Google 会话临时目录不在便携包内。[AGY-LOG-PATH]")
    ordinary(session)
    if not session.is_dir():
        raise PortableError("Google 会话临时目录不可用。[AGY-LOG-PATH]")
    log = session / "agy.log"
    ordinary(log)
    return ["--log-file", str(log), *args]


def drop_legacy_log_alias(home):
    """Remove only verified legacy aliases pinned agy used for its own logs."""
    cli = home / ".gemini/antigravity-cli"
    ordinary(cli)
    logs = cli / "log"
    for name in ("cli.log", "cli.log.tmp"):
        alias = cli / name
        try:
            left = alias.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(left.st_mode):
            if getattr(left, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_DIRECTORY:
                continue
            # Windows retains the upstream latest-log shortcut as a file
            # symlink on some builds. Read its target string as metadata and
            # touch only a standard dated log in this exact real directory.
            ordinary(logs)
            raw = os.readlink(alias)
            target = Path(raw)
            if os.name == "nt" and raw.startswith("\\\\?\\"):
                target = Path(raw[4:])
            if not re.fullmatch(r"cli-[0-9]{8}_[0-9]{6}\.log", target.name):
                continue
            if target not in (Path("log") / target.name, logs / target.name):
                continue
            real = logs / target.name
            try:
                dated = real.lstat()
            except FileNotFoundError:
                # A previous cleanup may have left this exact
                # log shortcut dangling. There is no target data to preserve.
                dated = None
            if dated is not None and (not stat.S_ISREG(dated.st_mode) or dated.st_nlink != 1
                                      or getattr(dated, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                continue
            again = alias.lstat()
            if not stat.S_ISLNK(again.st_mode) or again.st_ino != left.st_ino or os.readlink(alias) != raw:
                raise PortableError("Google 旧日志状态已变更，请重新打开启动器。[AGY-LOG-CHANGED]")
            alias.unlink()  # Remove the shortcut, never its target.
            say("已移除已失效的 Google 旧日志链接；未改动账号凭证。" if dated is None else
                "已移除旧版 Google 日志的重复文件名，原始日志和账号凭证保留。")
            continue

        def identity(info):
            if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 2 or not info.st_ino or
                    getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
                return None
            return (info.st_dev, info.st_ino)
        key = identity(left)
        if key is None:
            continue
        ordinary(logs)  # never open or traverse a linked logs directory
        if not logs.is_dir():
            continue
        with os.scandir(logs) as entries:
            for entry in entries:
                if re.fullmatch(r"cli-[0-9]{8}_[0-9]{6}\.log", entry.name) and identity(
                        os.stat(entry.path, follow_symlinks=False)) == key:
                    # Only the known duplicate name is unlinked; the dated
                    # log still owns the data. Unknown links fail closed below.
                    if identity(alias.lstat()) != key:
                        raise PortableError("Google 旧日志状态已变更，请重新打开启动器。[AGY-LOG-CHANGED]")
                    alias.unlink()
                    say("已移除旧版 Google 日志的重复文件名，原始日志和账号凭证保留。")
                    break


def check_profile(home):
    pending = [home]
    while pending:
        with os.scandir(pending.pop()) as entries:
            for entry in entries:
                # Windows DirEntry.stat reports st_nlink=0 even on ordinary files.
                info = os.stat(entry.path, follow_symlinks=False)
                reparse = getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
                if stat.S_ISLNK(info.st_mode) or reparse or (stat.S_ISREG(info.st_mode) and info.st_nlink != 1):
                    relative = Path(entry.path).relative_to(home)
                    # repr escapes terminal control bytes. Show only the local
                    # relative entry, never its target or file/credential contents.
                    if stat.S_ISLNK(info.st_mode) or reparse:
                        kind = f"重解析点 0x{getattr(info, 'st_reparse_tag', 0):08x}" if reparse else "符号链接"
                    else:
                        kind = f"文件链接计数 {info.st_nlink}"
                    raise PortableError(f"Google 个人目录含链接：[AGY-PROFILE-LINK] antigravity/home/{relative.as_posix()!r}（{kind}）。"
                                        "为保护包外路径，启动器未跟随或删除此项目。")
                if stat.S_ISDIR(info.st_mode):
                    pending.append(entry.path)


def main(args):
    root = Path(__file__).resolve().parents[2]
    home = root / "antigravity/home"
    work = Path(os.environ.get("ANTIGRAVITY_PORTABLE_WORK", ""))
    if (os.name != "nt" or Path(os.environ.get("ANTIGRAVITY_PORTABLE_ROOT", "")) != root
            or Path(os.environ.get("HOME", "")) != home or not work.is_relative_to(root / "work")
            or ".." in work.parts):
        raise PortableError("请从便携包客户端选择入口启动 Antigravity。")
    ordinary(home)
    ordinary(work)
    pending = root / GOOGLE_RESTORE_PENDING
    ordinary(pending)
    if pending.exists() and args != ["--antigravity-backup-restore"]:
        say("Google 还原尚未完成。请放回同一份备份后运行 "
            "启动AI.bat --antigravity --antigravity-backup-restore。不会启动 Google 或覆盖账号。"
            "[AGY-BACKUP-PENDING]")
        return 2
    # Inspect metadata only, before reading preferences or running the CLI.
    # A nested junction or hard link could otherwise redirect writes out of the profile.
    drop_legacy_log_alias(home)
    check_profile(home)
    settings = args == ["--antigravity-menu"]
    local_history = read_only_history(args)
    history_notice = " 本次只查看便携包内的 Google 会话或帮助，不修改设置或账号。"
    try:
        session = Session(root, home, work)
    except UnreadablePreferences as exc:
        if len(args) == 1 and args[0] in GOOGLE_BACKUP_ACTIONS:
            return Session(root, home, work, recover=True).dispatch(args)
        if args == ["--antigravity-check"]:
            say(str(exc) + " 本次仅检查便携组件。")
            return Session(root, home, work, recover=True).check(settings_available=False)
        if local_history or read_only_cli_info(args):
            say(str(exc) + (history_notice if local_history else " 本次只查询版本或帮助。"))
            session = Session(root, home, work, recover=True)
        elif settings or not args:
            say(str(exc))
            return BACK
        else:
            raise
    except InvalidPreferences:
        if len(args) == 1 and args[0] in GOOGLE_BACKUP_ACTIONS:
            return Session(root, home, work, recover=True).dispatch(args)
        if args == ["--antigravity-check"]:
            say("Google 设置无法读取，请按 G 重新选择并保存。本次仅检查便携组件，不修改设置或账号。")
            return Session(root, home, work, recover=True).check(settings_available=False)
        if local_history:
            # Native conversation listings are local and do not use saved proxy
            # or workspace settings. Keep auth and session resume gated below.
            say("Google 设置无法读取。" + history_notice)
        elif read_only_cli_info(args):
            # Version/help are needed to diagnose a broken launcher profile.
            # Do not use fallback preferences for auth, account status or tasks.
            say("Google 设置无法读取。这里只查询版本或帮助，不修改设置；启动会话前请按 G 重新保存。")
        elif settings:
            say("Google 设置无法读取。仅在你明确选择保存后才替换设置，不会清除账号凭证。")
        elif not args:
            say("Google 设置无法读取。请按 G 重新选择并保存；不会清除账号凭证。")
            return BACK
        else:
            raise
        session = Session(root, home, work, recover=True)
    session.managed_menu = interactive_console()
    if settings:
        return session.guided(settings=True)
    if args:
        return session.dispatch(args)
    # Keep scripted menu navigation / offline diagnostics non-authorizing.
    if interactive_console():
        return session.quick_start()
    return session.menu()


if __name__ == "__main__":
    try:
        with portable_console():
            sys.exit(main(sys.argv[1:]))
    except EOFError:
        sys.exit(0)
    except KeyboardInterrupt:
        sys.exit(130)
    except PortableError as exc:
        say(str(exc))
        sys.exit(2)
    except OSError as exc:
        say(f"Windows 无法启动便携组件或保存设置。[AGY-OS-{getattr(exc, 'winerror', None) or exc.errno}]")
        sys.exit(2)
