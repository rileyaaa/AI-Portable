"""Private Windows qualification; uses exact published RC and a local candidate."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import runpy
import re
import subprocess
import sys
import tempfile
import zipfile

HERE = Path(__file__).resolve()
SOURCE = HERE.parents[2]
OLD_SUM = "91638db1c13e467a47eaca00b97585907438fe87ba37491a55e2a9b5ee5b8f3f"
PROFILE = "antigravity/home/.gemini/antigravity-cli"
GOOGLE_SLOT = PROFILE + "/antigravity-oauth-token"
BOX = "data/antigravity/auth/auth-google-antigravity.dat"
MARKER = "home/.agy-google-restore.pending"
LABELS = ("工作区 work：还原为发布状态", "插件 plugins：还原为发布状态", "技能 skills：还原为发布状态")


def check(value, note):
    if not value:
        raise AssertionError(note)


def stage(archive, selected, expected=None):
    if expected:
        with archive.open("rb") as f:
            check(hashlib.file_digest(f, "sha256").hexdigest() == expected, "published RC archive digest")
    with zipfile.ZipFile(archive) as z:
        entries = z.namelist()
        usable = [x for x in entries if PurePosixPath(x).name == "启动AI.bat"]
        check(len(usable) == 1, "exact packaged BAT")
        base = PurePosixPath(usable[0]).parent
        check(base == PurePosixPath(".") or len(base.parts) == 1, "single archive root")
        z.extractall(selected)  # exact published checksum or local owner-verified artifact
    return selected / Path(*base.parts)


def call(root, host, harness, command):
    # On Windows subprocess.run(..., capture_output=True) can wait forever
    # after a timeout if a grandchild inherited the output pipe. Avoid pipes
    # and terminate the whole BAT tree while its parent PID is still alive.
    cmd = Path(harness["CMD"])
    with tempfile.TemporaryFile() as stdout, tempfile.TemporaryFile() as stderr:
        child = subprocess.Popen([str(cmd), "/d", "/v:off", "/c", *command],
                                 cwd=root, env=harness["fixture_environment"](host),
                                 stdin=subprocess.DEVNULL, stdout=stdout, stderr=stderr)
        try:
            rc = child.wait(timeout=110)
        except subprocess.TimeoutExpired:
            print("Windows BAT exceeded 110s, stopping process tree", flush=True)
            try:
                subprocess.run([str(cmd.with_name("taskkill.exe")), "/PID", str(child.pid), "/T", "/F"],
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
            finally:
                if child.poll() is None:
                    child.kill()
                child.wait(timeout=5)
            raise TimeoutError("Windows BAT exceeded 110s") from None
        stdout.seek(0)
        stderr.seek(0)
        return rc, stdout.read() + stderr.read()


def observe(root, host, harness, *, after):
    for attempt in (1, 2):
        rc, out = call(root, host, harness, ("启动AI.bat", "--antigravity", "login", "--status"))
        check(rc == 1 and "尚未登录".encode() in out, f"native signed-out status attempt={attempt} candidate={after} rc={rc}")
    rc, out = call(root, host, harness, ("启动AI.bat", "--antigravity", "conversations", "list"))
    check(rc == 0 and b"No saved conversations found." in out,
          f"local official history startup candidate={after} rc={rc}")
    cli = root / PROFILE
    current = cli / "cli.log"
    kind = "absent"
    mate = False
    if current.is_symlink():
        kind = "symlink"
    elif current.exists():
        state = current.lstat()
        kind = "hard" if state.st_nlink == 2 else "ordinary" if state.st_nlink == 1 else "other"
        directory = cli / "log"
        if kind == "hard" and directory.is_dir() and not directory.is_symlink():
            for entry in directory.glob("cli-????????_??????.log"):
                info = entry.lstat()
                mate |= (info.st_dev, info.st_ino, info.st_nlink) == (state.st_dev, state.st_ino, 2)
    print(f"REAL_AGY_NATIVE_PREAUTH_LOG candidate={after} status_reopens=2 history=ok kind={kind} dated_peer={mate}",
          flush=True)
    if after:
        check(kind in ("ordinary", "absent"), "new clean profile retained a linked native log name")


def witness(root, *, candidate, r3_layout=False):
    values = {GOOGLE_SLOT: b"inert-native-slot",
              "home/auth-browser.json": b"inert Codex slot",
              "home/plugins/verify-user-item.txt": b"preserved plugin",
              "home/skills/test-private-note.txt": b"preserved skill",
              "work/verify-user-item.txt": b"reset work", "tmp/verify-user-cache.log": b"reset cache"}
    if candidate:
        values[BOX] = b"encrypted-format-reservation-fixture"
    if r3_layout:
        values.update({
            "data/codex/auth/auth-browser.json": b"inert browser backup",
            "data/codex/auth/auth-account-json.json": b"inert JSON backup",
            "home/auth.json": b"inert active login marker",
            "extensions/skills/review-fixture/SKILL.md": b"---\nname: review-fixture\ndescription: Synthetic local test only\n---\n",
            "extensions/plugins/fixture-owned.txt": b"inert user plugin",
            "extensions/mcp/fixture-owned.toml": b"# inert user MCP configuration\n",
            "work/demo_codex/child/reset.txt": b"selected work",
            "work/demo_google/reset.txt": b"selected work",
        })
        # Use the bundled public reader as an inert local stdio endpoint,
        # with actual valid config tables and distinct names in each slot.
        from json import dumps
        command=str(root/"tool/node/node.exe")
        args=[str(root/"system/public-web.js"),str(root/"work")]
        def server(name):
            return (f"[mcp_servers.{name}]\ncommand = "+dumps(command)
                    +"\nargs = "+dumps(args)
                    +'\nenabled_tools = ["list_tabs"]\nrequired = true\n'
                    +'default_tools_approval_mode = "approve"\n').encode()
        personal={
            "home/portable-extensions.toml":server("r3_retained_codex"),
            "home/portable-extensions.legacy.toml":server("r3_pending_recovery"),
            "extensions/mcp/codex.toml":server("r3_retained_extension"),
            "antigravity/home/.gemini/config/mcp_config.json":dumps({"mcpServers":{
                "r3_retained_google":{"command":command,"args":args}}},ensure_ascii=True).encode(),
        }
        check(not any((root/rel).exists() for rel in personal),
              "Personal MCP configuration must not be present in the original release ZIP")
        values.update(personal)
        if (root / "config/api.env").is_file():
            values["config/api.env"] = b"base_url = https://fixture.invalid/v1\napi_key = inert-fixture\nmodel = fixture\n"
        rel = "config/codex.toml"
        data = (root / rel).read_bytes()
        replacement, n = re.subn(rb'(?m)^workspace\s*=\s*"[^"]*"', b'workspace = "demo_codex/child"', data)
        check(n == 1, "R3 actual configured workspace field")
        values[rel] = replacement
        rel = "config/antigravity.toml"
        values[rel] = (root/rel).read_bytes()
        check(re.search(rb'(?m)^workspace\s*=\s*""', values[rel]), "actual Google TOML must inherit its G menu")
        menu = root / "antigravity/home/menu.json"
        menu.parent.mkdir(parents=True, exist_ok=True)
        google = runpy.run_path(str(root/"tool/antigravity/menu.py"))
        google["Preferences"](workspace="demo_google", model="fixture-menu-model",
                              effort="high", screen="never", display="quiet").save(menu)
        values["antigravity/home/menu.json"] = menu.read_bytes()
    values["env.ps1"] = (root / "env.ps1").read_bytes()
    for name, value in values.items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(value)
    alias, dated = seed_log(root)
    return values, alias, dated


def seed_log(root):
    # Re-seed only the explicitly disposable native log, not any settings
    # or auth witnesses, between consecutive successful cleanup choices.
    alias, dated = root / PROFILE / "cli.log", root / PROFILE / "log/cli-20991201_101112.log"
    dated.parent.mkdir(parents=True, exist_ok=True)
    if alias.exists() or alias.is_symlink():
        alias.unlink()  # Known file from this runner's disposable preauth probe.
    dated.write_bytes(b"inert timed log")
    os.link(dated, alias)
    stat = alias.lstat()
    check(stat.st_nlink == 2 and dated.lstat().st_ino == stat.st_ino, "NTFS controlled two-name log")
    return alias, dated


def drive(root, host, harness, witness_, *, refusal, approval=False, keep_work=False):
    values, alias, dated = witness_
    env = dict(harness["fixture_environment"](host),
               AI_PUBLIC_FACTORY_RESET_CASE="menu-work-refuse" if refusal else "menu-work-ok")
    with harness["Console"](root, env, columns=215, codepage=936) as terminal:
        for prompt, choice in zip(LABELS, ("N" if keep_work else "Y", "N", "N")):
            terminal.need(prompt, timeout=55)
            terminal.send(choice)
        if refusal:
            terminal.need("CLEANUP_STOPPED stage=INVENTORY code=Stop", timeout=95)
            terminal.need("CLEANUP_BLOCKED_ENTRY kind=HARD_LINK")
        else:
            terminal.need("CLEANUP_PREVIEW", timeout=105)
            terminal.need("work 保留" if keep_work else "work 还原")
            terminal.need("plugins 保留")
            terminal.need("skills 保留")
            terminal.need("输入 RESET")
            check(alias.lstat().st_nlink == 2 and all((root / k).read_bytes() == v for k, v in values.items()),
                  "preview did not mutate the existing paired link or state")
            terminal.send("RESET" if approval else "")
            terminal.need("CLEANUP_RESET_OK" if approval else "CLEANUP_CANCELLED", timeout=105)
        terminal.finish()
    removed = ("tmp/",) if keep_work else ("work/", "tmp/")
    if approval:
        check(not alias.exists() and not dated.exists(), "both aliases of an explicitly reset log must be gone")
        check(all(not (root / k).exists() for k in values if k.startswith(removed)), "selected work and cache removal")
    else:
        check(alias.lstat().st_nlink == dated.lstat().st_nlink == 2, "cancel or refusal preserves both names")
    check(all(hashlib.sha256((root / k).read_bytes()).digest() == hashlib.sha256(v).digest()
              for k, v in values.items() if not (approval and k.startswith(removed))),
          "login files, PS1, settings and retained items stayed byte-identical")
    print(f"WINDOWS_RESET_BAT work:{'N' if keep_work else 'Y'} plugins:N skills:N refusal={refusal} confirm={approval}", flush=True)


def isolation(root, host, harness):
    rc, out = call(root, host, harness, ("检查隔离.bat", "-PackageOnly"))
    check(rc == 0 and b"PACKAGE_CHECK=OK" in out and b"HOST_RESIDUE_SCOPE=NOT_SCANNED" in out,
          f"relocated bundled NTFS tree offline check rc={rc}")
    entries = (BOX, MARKER)
    for rel in entries:
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        # Wrong-type state must not look absent. Pending is invalid even as a
        # plain file. Neither check may read or modify the witness.
        if rel == MARKER:
            dest.write_bytes(b"synthetic pending status only")
        else:
            dest.mkdir()
        rc, out = call(root, host, harness, ("检查隔离.bat", "-PackageOnly"))
        check(rc == 0 and b"PACKAGE_CHECK=WARN" in out
              and ("PACKAGE_STATE_INVALID=" + rel).encode() in out and dest.exists(),
              "exact fixed Google state is reported only by relative path")
        dest.rmdir() if dest.is_dir() else dest.unlink()
    print("WINDOWS_ISOLATION_BAT plain_copy=ok wrong_type=warn pending=warn host_scan=off", flush=True)


def backup_entry(root, host, harness):
    command = ("启动AI.bat", "--antigravity")
    backup = root / BOX
    check(not backup.exists(), "clean candidate does not ship a Google backup")
    for op, tag in (("--antigravity-backup-export", b"AGY-BACKUP-STATUS"),
                    ("--antigravity-backup-restore", b"AGY-BACKUP-MISSING")):
        rc, text = call(root, host, harness, (*command, op))
        check(rc == 2 and tag in text and not backup.exists(),
              f"Backup refusal mismatch: {op}, rc={rc}, expected={tag.decode()}, "
              f"format_error={b'AGY-BACKUP-FORMAT' in text}, box_exists={backup.exists()}")
    backup.write_bytes(b"inert invalid backup file")
    rc, text = call(root, host, harness, (*command, "--antigravity-backup-restore"))
    check(rc == 2 and b"AGY-BACKUP-FORMAT" in text and not (root / GOOGLE_SLOT).exists(),
          "actual launcher rejects an invalid backup without writing a native slot")
    backup.unlink()
    pending = root / MARKER
    pending.write_bytes(b"inert transaction marker")
    rc, text = call(root, host, harness, (*command, "login", "--status"))
    check(rc == 2 and b"AGY-BACKUP-PENDING" in text and pending.is_file(),
          "actual Google launcher stops on an incomplete restore before account operations")
    pending.unlink()
    print("WINDOWS_GOOGLE_BACKUP_BAT empty_export=refused missing_restore=refused invalid=refused pending=blocked", flush=True)


def main():
    check(os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true", "private Windows runner only")
    harness = runpy.run_path(str(HERE.with_name("public-launchers.py")))
    old_release, current = map(Path, sys.argv[1:])
    with tempfile.TemporaryDirectory(prefix="portable-agy-recovery-", dir=os.environ["RUNNER_TEMP"]) as directory:
        base = Path(directory)
        host = base / "empty-host"
        host.mkdir()
        old = stage(old_release, base / "已发", OLD_SUM)
        new = stage(current, base / "驗收副本")
        observe(old, host, harness, after=False)
        observe(new, host, harness, after=True)
        isolation(new, host, harness)
        backup_entry(new, host, harness)
        drive(old, host, harness, witness(old, candidate=False), refusal=True)
        new_samples = witness(new, candidate=True)
        drive(new, host, harness, new_samples, refusal=False)
        drive(new, host, harness, new_samples, refusal=False, approval=True)
        check(not list(host.iterdir()), "host fixture mutated")
    print("AGY_RECOVERY_WINDOWS_PACKAGED=PASS; no account login, upload, or release", flush=True)


if __name__ == "__main__":
    main()
