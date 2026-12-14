"""Stage a disposable, pinned upstream test tree. Never write the packaged clients."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
import tarfile


HERE = Path(__file__).resolve().parent
COMMIT = "58a34cdec07973026e933ce8ee6d436df11d22b9"
TREE = "6d2ef2fbbd4b3e2f6b1e9281e1e2dc0a0447afd3"
PATCH = "0b9990d3c7ed27babef4c89085fef308caae1f807e42e399f3df51e203714938"
LOCK = "0cc3dc3dd8dd7a0941d6b8412ce6f915186345ee171011d92cc0a035a43ae6ab"
RELEASE_LOCK = "65c0f74aa70fa209494a5e36fe77c858ed334d95af9ef06d6eec93e7aeb39733"
V8_REV = "90a65f887a0c0f048f3784afbcb320b373c8a2e0"
V8_ARCHIVE = "b0b188d1f1d851abd78337818a28a15e84f143b082ce966976e9206617684373"


def check(condition, description):
    if not condition:
        raise ValueError(description)


def verified(data, expected):
    check(sha256(data).hexdigest() == expected, f"expected SHA256 {expected}")
    return data


def stage_vendor(work, src):
    # Cargo resolves the whole workspace even though this test target does
    # not link V8. Use the precise source archive pinned by Codex's Bazel build
    # instead of recursively fetching V8. Never substitute a different crate.
    archive = work / "v8.tar.gz"
    verified(archive.read_bytes(), V8_ARCHIVE)
    module = (src / "MODULE.bazel").read_text(encoding="utf-8")
    check(V8_ARCHIVE in module and V8_REV in module, "V8 pin changed")
    folder = work / "vendor" / "v8-152.2.0"
    folder.mkdir(parents=True)
    files = {}
    with tarfile.open(archive, "r:gz") as inputs:
        for entry in inputs:
            if entry.isdir():
                continue
            name = Path(entry.name).relative_to(f"rusty_v8-{V8_REV}")
            check(entry.isfile() and ".." not in name.parts, "unexpected V8 entry")
            data = inputs.extractfile(entry).read()
            output = folder / name
            output.parent.mkdir(parents=True, exist_ok=True)
            with output.open("xb") as stream:
                stream.write(data)
            files[name.as_posix()] = sha256(data).hexdigest()
    check(len(files) == 163, "incomplete V8 source")
    (folder / ".cargo-checksum.json").write_text(
        json.dumps({"files": files, "package": None}, sort_keys=True), encoding="utf-8"
    )
    (work / "exact.toml").write_text(
        '[source.codex-v8]\n'
        'git = "https://github.com/openai-oss-forks/rusty_v8.git"\n'
        f'rev = "{V8_REV}"\n'
        'replace-with = "exact-v8"\n'
        '[source.exact-v8]\n'
        f'directory = {json.dumps(folder.parent.as_posix())}\n',
        encoding="utf-8",
    )


def stage(work, target):
    check(target in {"cli", "tui", "lifecycle"}, "unknown probe target")
    src = work / "src"
    check(not src.is_symlink() and (src / ".git").is_dir(), "missing temporary checkout")
    check(not HERE.is_relative_to(src), "refusing in-place changes")
    manifest = HERE.parents[1] / "cores/codex/runtime-manifest.json"
    pin = json.loads(manifest.read_bytes())
    check(pin["version"] == "0.177.3" and pin["target"] == "x86_64-pc-windows-msvc",
          "rebase the candidate for the bundled version before running")

    def git(*args, data=None):
        return subprocess.check_output(
            ["git", "-c", "core.autocrlf=false", *args], cwd=src, input=data
        )

    check(git("rev-parse", "HEAD").strip().decode() == COMMIT, "wrong commit")
    check(git("rev-parse", "HEAD^{tree}").strip().decode() == TREE, "wrong tree")
    check(not git("status", "--porcelain"), "use a fresh upstream checkout")
    patch = verified((HERE / "manual.patch").read_bytes().replace(b"\r\n", b"\n"), PATCH)
    git("apply", "--unidiff-zero", "--check", "-", data=patch)
    git("apply", "--unidiff-zero", "-", data=patch)
    git("diff", "--check")
    # Verify both login entry points and the shared opt-in code before building.
    rust = src / "codex-rs"
    for path, digest in {
        "tui/src/onboarding/auth.rs": "39b1ab5501af27900874af3563602167707be11997e6540ae563ec80bdee89e1",
        "cli/src/login.rs": "93cb14a100b74b9b1643e5585371cb580936e54411a3c89161c9fcd6c592609a",
        "login/src/lib.rs": "282eeba2b412cbbd64b028c312dcf247bb689bd2bf7060976f8b61aec7195236",
    }.items():
        verified((rust / path).read_bytes(), digest)

    # Equivalent to release cargo update --workspace for this exact tag.
    # These 180 local versions are the ONLY changes to the 1,522-entry lock.
    lock = rust / "Cargo.lock"
    original = verified(lock.read_bytes(), LOCK)
    updated = original.replace(b'version = "0.0.0"', b'version = "0.177.3"')
    lock.write_bytes(verified(updated, RELEASE_LOCK))
    stage_vendor(work, src)
    print(f"Verified {target}: Codex {COMMIT}, manual patch {PATCH}, workspace lock {RELEASE_LOCK}")
    if target in {"cli", "lifecycle"}:
        # This path must use upstream's main() and no instrumentation.
        changed = git("diff", "--name-only").decode().splitlines()
        check(sorted(changed) == [
            "codex-rs/Cargo.lock",
            "codex-rs/cli/src/login.rs",
            "codex-rs/login/src/lib.rs",
            "codex-rs/tui/src/onboarding/auth.rs",
        ], "unexpected candidate edits")
        return

    # Add only a probe entry to a disposable working copy. Normal (non-test)
    # production configuration; all existing modules and features stay enabled.
    additions = {
        "onboarding/auth.rs": (HERE / "probe.rs").read_bytes(),
        "onboarding/mod.rs": b"pub(crate) use auth::portable_probe;",
        "lib.rs": b"fn main() { onboarding::portable_probe(); }",
    }
    for path, addition in additions.items():
        with (rust / "tui/src" / path).open("ab") as stream:
            stream.write(b"\n" + addition + b"\n")


if __name__ == "__main__":
    stage(Path(sys.argv[1]).resolve(strict=True), sys.argv[2] if len(sys.argv) > 2 else "tui")
