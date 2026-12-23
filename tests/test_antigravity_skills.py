"""Synthetic-profile regressions for the one-way Antigravity discovery adapters."""
import hashlib
import io
import importlib.util
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch


ROOT = Path(__file__).absolute().parents[1]
SPEC = importlib.util.spec_from_file_location("antigravity_skills", ROOT / "tool/antigravity-skills.py")
skills = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(skills)


class Discovery(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "可移動 package"
        self.src = self.root / "home/skills"
        self.src.mkdir(parents=True)
        self.profile = self.root / "antigravity/home"
        self.target = self.profile / ".gemini/config/skills"

    def source(self, name, description="An explicitly requested task"):
        path = self.src / name / "SKILL.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(f"---\nname: {name}\ndescription: {description}\n---\n\nUnique source body.\n")
        return path

    def sync(self):
        skills.sync(self.root, self.profile)

    def output(self, name):
        return self.target / skills.adapter_name(name) / "SKILL.md"

    def test_shared_extension_google_first_then_codex_and_no_duplicate(self):
        source = self.root / 'extensions/skills/demo/SKILL.md'
        source.parent.mkdir(parents=True)
        source.write_text('---\nname: demo\ndescription: shared\n---\n\nUser guide body.', encoding='utf8')
        self.sync()
        google = self.output('demo')
        stamp = google.stat().st_mtime_ns
        skills.sync_codex(self.root)
        codex = self.src / 'portable-demo/SKILL.md'
        self.sync()
        self.assertEqual(stamp,google.stat().st_mtime_ns)
        self.assertFalse(self.output('portable-demo').exists())
        for file in google, codex:
            self.assertIn(b'extensions\\skills\\demo', file.read_bytes())
            self.assertNotIn(b'User guide body', file.read_bytes())
        codex.write_text('Personal edit')
        source.unlink()
        skills.sync_codex(self.root)
        self.sync()
        self.assertFalse(google.exists())
        self.assertEqual(codex.read_text(),'Personal edit')

    def test_personal_skills_take_precedence_over_extension_adapters(self):
        source = self.root / 'extensions/skills/demo/SKILL.md'
        source.parent.mkdir(parents=True)
        source.write_text('---\nname: demo\ndescription: shared\n---\n')
        original = self.source('portable-demo','Personal')
        self.source('demo','Native')
        skills.sync_codex(self.root)
        self.sync()
        self.assertIn(b'Personal',original.read_bytes())
        self.assertIn(b'Native',self.output('demo').read_bytes())

    def test_extension_updates_and_removed_source(self):
        source = self.root / 'extensions/skills/demo/SKILL.md'
        source.parent.mkdir(parents=True)
        codex = self.src / 'portable-demo/SKILL.md'
        for description in ('original','update'):
            source.write_text(f'---\nname: demo\ndescription: {description}\n---\n')
            skills.sync_codex(self.root)
            self.sync()
            for file in codex, self.output('demo'):
                self.assertIn(description.encode(),file.read_bytes())
        source.unlink()
        self.sync()
        skills.sync_codex(self.root)
        self.assertFalse(codex.exists())
        self.assertFalse(self.output('demo').exists())

    def test_shipped_and_custom_guides_use_the_original_resources(self):
        source = ROOT / "home/skills"
        guides = skills.discover(source)
        self.assertEqual(set(guides), {"browser-debug", "course-assistant", "docx", "pdf",
                                       "pdf-library", "portable-ssh", "pptx", "windows-desktop", "xlsx"})
        for name in guides:
            self.assertIn(("home\\skills\\" + name).encode(), guides[name])
        self.source("custom")
        self.source("apk-test-router")
        self.source("mumu-adb")
        self.source(".system/private")
        self.sync()
        stub = self.output("custom")
        self.assertEqual([p.name for p in self.target.iterdir()], ["antigravity-custom"])
        self.assertNotIn(b"Unique source body", stub.read_bytes())
        self.assertNotIn(str(self.root).encode(), stub.read_bytes())
        stamp = stub.stat().st_mtime_ns
        self.sync()
        self.assertEqual(stamp, stub.stat().st_mtime_ns)

    def test_escaped_unicode_descriptions_roundtrip_without_changing_source(self):
        for desc in ("Open 📁 with 中文", "a\x7f\x81\x85\u2028\u2029b", r"Use \ud800 literally"):
            with self.subTest(description=ascii(desc)):
                src = self.source("custom", json.dumps(desc))
                original = src.read_bytes()
                self.sync()
                guide = self.output("custom")
                header = guide.read_bytes().split(b"---\n", 2)[1]
                self.assertEqual(skills.yaml.safe_load(header)["description"], desc)
                self.assertEqual(src.read_bytes(), original)
                self.assertNotIn(b"Unique source body", guide.read_bytes())
                stamp = guide.stat().st_mtime_ns
                self.sync()
                self.assertEqual(guide.stat().st_mtime_ns, stamp)

    def test_one_broken_guide_keeps_its_adapter_and_does_not_block_others(self):
        self.source("editing", "Known good")
        self.sync()
        adapter = self.output("editing")
        original = adapter.read_bytes()
        for i, bad in enumerate((r'"\ud800"', r'"\udc00"', r'"\UFFFFFFFF"', "!!bool incomplete",
                                 "!!timestamp incomplete", "!!int", "!!float",
                                 "[" * 1024 + "]" * 1024)):
            with self.subTest(index=i):
                src = self.source("editing", bad)
                saved = src.read_bytes()
                other = f"Unrelated guide {i}"
                self.source("other", other)
                self.sync()
                self.assertEqual(src.read_bytes(), saved)
                self.assertEqual(adapter.read_bytes(), original)
                self.assertEqual(self.output("other").read_bytes(), skills.guide("other", other))
        self.source("editing", "Repaired")
        self.sync()
        self.assertEqual(adapter.read_bytes(), skills.guide("editing", "Repaired"))

    def test_reader_lock_keeps_existing_guide_and_refreshes_others(self):
        source = self.source("locked", "Last known good")
        self.source("updated", "Old unrelated description")
        self.sync()
        before = self.output("locked").read_bytes()
        source.write_text("---\nname: locked\ndescription: New pending description\n---\n", encoding="utf-8")
        self.source("updated", "New unrelated description")
        open_file = Path.open
        for error in (PermissionError(13, "read temporarily denied"),
                      FileNotFoundError(2, "editor is replacing the file")):
            with self.subTest(error=type(error).__name__):
                def temporarily_unavailable(path, *args, **kwargs):
                    if path == source:
                        raise error
                    return open_file(path, *args, **kwargs)

                with patch.object(Path, "open", temporarily_unavailable):
                    self.sync()
                self.assertEqual(self.output("locked").read_bytes(), before)
                self.assertEqual(self.output("updated").read_bytes(),
                                 skills.guide("updated", "New unrelated description"))
        self.sync()
        self.assertEqual(self.output("locked").read_bytes(),
                         skills.guide("locked", "New pending description"))

    def test_lock_while_reading_header_defers_only_that_guide(self):
        source = self.source("busy", "Original")
        self.source("other", "Original other")
        self.sync()
        target = self.output("busy")
        before = target.read_bytes()
        self.source("busy", "Changed")
        self.source("other", "Updated other")
        open_file = Path.open

        class LockedReader(io.BytesIO):
            def readline(self, size=-1):
                if self.tell() != 0:
                    raise PermissionError(13, "editing lock during a header read")
                return super().readline(size)

        def deny_read(path, *args, **kwargs):
            if path == source:
                return LockedReader(b"---\n")
            return open_file(path, *args, **kwargs)

        with patch.object(Path, "open", deny_read):
            self.sync()
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(self.output("other").read_bytes(), skills.guide("other", "Updated other"))
        self.sync()
        self.assertEqual(target.read_bytes(), skills.guide("busy", "Changed"))

    def test_unexpected_io_failure_does_not_mask_a_broken_disk(self):
        source = self.source("unreadable")
        open_file = Path.open

        def offline_disk(path, *args, **kwargs):
            if path == source:
                raise OSError(5, "disk error")
            return open_file(path, *args, **kwargs)

        with patch.object(Path, "open", offline_disk), self.assertRaises(OSError):
            self.sync()
        self.assertFalse(self.output("unreadable").exists())

    def test_long_real_world_names_keep_the_skill_id_valid(self):
        for length in range(1, 65):
            for index in range(1, length - 1):
                name = "a" * index + "-" + "b" * (length - index - 1)
                generated = skills.adapter_name(name)
                self.assertTrue(skills.valid_id(generated), (name, generated))
                if length <= 52:
                    self.assertEqual(generated, "antigravity-" + name)
        name = "customer-account-reconciliation-job-quarterly-report-2026"
        self.source(name)
        self.sync()
        self.assertIn("name: " + self.output(name).parent.name, self.output(name).read_text())

    def test_long_skill_upgrade_migrates_only_unchanged_managed_folders(self):
        installed, pending, cases = {}, {}, {}
        for case in ("ordinary", "edited", "deleted", "occupied", "extra", "pending"):
            name = "customer-account-reconciliation-job-quarterly-report-" + case
            self.source(name)
            suffix = hashlib.sha256(name.encode()).hexdigest()[:15]
            old = self.target / ("antigravity-" + name[:36] + "-" + suffix) / "SKILL.md"
            new = self.target / ("antigravity-" + name[:35] + "-" + suffix) / "SKILL.md"
            old.parent.mkdir(parents=True)
            legacy = ("---\nname: " + old.parent.name + "\ndescription: old\n---\n").encode()
            old.write_bytes(legacy)
            (pending if case == "pending" else installed)[name] = skills.fingerprint(old)
            cases[case] = old, new
            if case == "edited":
                old.write_bytes(b"custom")
            elif case == "deleted":
                old.unlink()
            elif case == "occupied":
                new.parent.mkdir()
                new.write_bytes(b"own skill")
            elif case == "extra":
                old.with_name("notes.txt").write_bytes(b"personal")
        skills.save_state(self.profile / ".portable-skills.json", installed, pending)
        for _ in range(2):
            self.sync()
            for case, (old, new) in cases.items():
                if case in ("ordinary", "pending"):
                    self.assertFalse(old.parent.exists())
                    self.assertIn("name: " + new.parent.name, new.read_text())
                elif case == "occupied":
                    self.assertTrue(old.exists())
                    self.assertEqual(new.read_bytes(), b"own skill")
                else:
                    self.assertFalse(new.parent.exists())
                    if case == "edited":
                        self.assertEqual(old.read_bytes(), b"custom")
                    elif case == "deleted":
                        self.assertFalse(old.exists())
                    else:
                        self.assertEqual(old.with_name("notes.txt").read_bytes(), b"personal")

    def test_updates_remove_only_owned_content_and_respect_edits_and_deletions(self):
        items = {name: self.source(name) for name in ("added", "edited", "deleted", "removed", "foreign")}
        foreign = self.output("foreign")
        foreign.parent.mkdir(parents=True)
        foreign.write_text("custom native guide")
        self.sync()
        self.output("edited").write_text("customized discovery")
        self.output("deleted").unlink()
        extra = self.output("removed").with_name("my-notes.md")
        extra.write_text("keep")
        items["removed"].unlink()
        for name in ("added", "edited", "deleted", "foreign"):
            self.source(name, "New description")
        self.sync()
        self.assertIn("New description", self.output("added").read_text())
        self.assertEqual(self.output("edited").read_text(), "customized discovery")
        self.assertEqual(foreign.read_text(), "custom native guide")
        self.assertEqual(extra.read_text(), "keep")
        self.assertFalse(self.output("removed").exists())
        self.assertFalse(self.output("deleted").exists())
        items["edited"].unlink()
        self.sync()
        self.assertEqual(self.output("edited").read_text(), "customized discovery")

    def test_preserve_edit_or_removal_while_replacement_is_staged(self):
        for change in ("edit", "remove", "unchanged"):
            with self.subTest(change=change):
                name = "guide-" + change
                source = self.source(name, "Original")
                self.sync()
                target = self.output(name)
                old_digest = skills.fingerprint(target)
                self.source(name, "Updated")
                original = source.read_bytes()
                observed = []
                sync_file = os.fsync

                def edit_while_staging(fd):
                    sync_file(fd)
                    if not observed and any(target.parent.glob(".portable-skills-*.tmp")):
                        observed.append(True)
                        if change == "edit":
                            target.write_bytes(b"Personal note")
                        elif change == "remove":
                            target.unlink()

                with patch.object(skills.os, "fsync", edit_while_staging):
                    self.sync()
                self.assertEqual(observed, [True])
                self.sync()
                self.assertEqual(source.read_bytes(), original)
                self.assertFalse(list(target.parent.glob(".portable-skills-*.tmp")))
                installed, pending = skills.load_state(self.profile / ".portable-skills.json")
                self.assertFalse(pending)
                if change == "unchanged":
                    self.assertEqual(target.read_bytes(), skills.guide(name, "Updated"))
                    self.assertEqual(installed[name], skills.fingerprint(target))
                else:
                    self.assertEqual(installed[name], old_digest)
                    if change == "edit":
                        self.assertEqual(target.read_bytes(), b"Personal note")
                    else:
                        self.assertFalse(target.exists())

    def test_guide_final_move_never_overwrites_a_newer_user_file(self):
        for change in ("edit", "delete", "new", "both", "retired"):
            with self.subTest(change=change):
                name = "save-" + change
                self.source(name, "Old description")
                self.sync()
                path = self.output(name)
                old_digest = skills.fingerprint(path)
                previous = skills.previous_file(path, old_digest)
                if change == "retired":
                    (self.src / name / "SKILL.md").unlink()
                else:
                    self.source(name, "Replacement")
                rename = os.rename
                events = []

                def save_before_move(source, dest):
                    if Path(source) != path:
                        return rename(source, dest)
                    events.append(change)
                    if change == "delete":
                        path.unlink()
                    elif change in ("edit", "both", "retired"):
                        path.write_bytes(b"Personal edit")
                    rename(source, dest)
                    if change in ("new", "both"):
                        path.write_bytes(b"Newer personal edit")

                with patch.object(skills.os, "rename", save_before_move):
                    self.sync()
                self.assertEqual(events, [change])
                self.sync()
                if change == "delete":
                    self.assertFalse(path.exists())
                else:
                    expected = b"Newer personal edit" if change in ("new", "both") else b"Personal edit"
                    self.assertEqual(path.read_bytes(), expected)
                if change == "both":
                    self.assertEqual(previous.read_bytes(), b"Personal edit")
                else:
                    self.assertFalse(previous.exists())

    def test_interrupted_move_restores_edit_or_finishes_managed_refresh(self):
        for edit in (False, True):
            with self.subTest(edit=edit):
                name = "suspended-" + str(int(edit))
                self.source(name, "Old description")
                self.sync()
                path = self.output(name)
                previous = skills.previous_file(path, skills.fingerprint(path))
                self.source(name, "Replacement")
                rename = os.rename

                def stop_after_move(source, dest):
                    if Path(source) == path:
                        if edit:
                            path.write_bytes(b"Personal edit")
                        rename(source, dest)
                        raise OSError("Interrupted")
                    return rename(source, dest)

                with patch.object(skills.os, "rename", stop_after_move), self.assertRaises(OSError):
                    self.sync()
                self.assertTrue(previous.exists())
                self.sync()
                self.sync()
                expected = b"Personal edit" if edit else skills.guide(name, "Replacement")
                self.assertEqual(path.read_bytes(), expected)
                self.assertFalse(previous.exists())

    def test_inspection_rejects_missing_sources_without_repair_or_adapter_changes(self):
        self.profile.mkdir(parents=True)
        self.source("custom", "Version one")

        def inspect():
            before = {p: p.read_bytes() if p.is_file() else None for p in self.root.rglob("*")}
            try:
                skills.sync(self.root, self.profile, check_only=True)
            finally:
                self.assertEqual(before, {p: p.read_bytes() if p.is_file() else None for p in self.root.rglob("*")})

        inspect()
        self.sync()
        self.source("custom", "Updated")
        inspect()
        self.assertIn(b"Version one", self.output("custom").read_bytes())
        parked = self.src.with_name("parked")
        self.src.rename(parked)
        with self.assertRaises(FileNotFoundError):
            inspect()
        parked.rename(self.src)
        self.sync()
        self.assertIn(b"Updated", self.output("custom").read_bytes())
        state = self.profile / ".portable-skills.json"
        state.write_bytes(b"not valid")
        with self.assertRaises(ValueError):
            inspect()

    def test_google_first_after_a_legacy_reset_preserves_personal_guides(self):
        original = self.source("xlsx")
        self.sync()
        personal = self.target / "personal/SKILL.md"
        personal.parent.mkdir()
        personal.write_text("user guide")
        self.output("xlsx").write_text("user edit")
        # Older explicit resets removed the root itself, not only its children.
        original.unlink()
        original.parent.rmdir()
        self.src.rmdir()
        self.sync()
        self.assertEqual(list(self.src.iterdir()), [])
        self.assertEqual(personal.read_text(), "user guide")
        self.assertEqual(self.output("xlsx").read_text(), "user edit")
        self.source("xlsx", "Reinstalled")
        self.sync()
        self.assertEqual(self.output("xlsx").read_text(), "user edit")

    def test_recovery_does_not_replace_an_existing_file(self):
        self.src.rmdir()
        self.src.write_text("not a directory")
        with self.assertRaises(ValueError):
            self.sync()
        self.assertEqual(self.src.read_text(), "not a directory")

    def test_recover_after_adapter_write_before_final_state_save(self):
        self.source("custom")
        save = skills.save_state

        def interrupt(path, installed, pending):
            if not pending:
                raise OSError("interrupted after install")
            save(path, installed, pending)

        with patch.object(skills, "save_state", interrupt), self.assertRaises(OSError):
            self.sync()
        self.source("custom", "Changed while interrupted")
        self.sync()
        self.assertIn("Changed while interrupted", self.output("custom").read_text())

    def test_exclusive_and_unsafe_paths(self):
        self.source("custom")
        self.sync()
        with skills.exclusive(self.profile / ".portable-skills.lock"), self.assertRaises(OSError):
            self.sync()
        state = self.profile / ".portable-skills.json"
        state.write_text(json.dumps({"version": 1, "installed": {"../x": "0"*64}, "pending": {}}))
        with self.assertRaises(ValueError):
            self.sync()
        with self.assertRaises(ValueError):
            skills.sync(self.root, self.root / "home")

    def test_preexisting_hardlink_and_directory_link(self):
        original = self.source("custom")
        outside = self.root.parent / "user.md"
        outside.write_text("independent")
        target = self.output("custom")
        target.parent.mkdir(parents=True)
        os.link(outside, target)
        with self.assertRaises(ValueError):
            self.sync()
        self.assertEqual(outside.read_text(), "independent")
        target.unlink()
        other = self.root.parent / "linked-source"
        original.parent.rename(other)
        try:
            original.parent.symlink_to(other, target_is_directory=True)
        except OSError as exc:
            self.skipTest(str(exc))
        with self.assertRaises(ValueError):
            self.sync()


if __name__ == "__main__":
    unittest.main()
