"""Reject special filesystem entries before reporting or publishing a release."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
import socket
import stat
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from nebula_public.__main__ import main
from nebula_public.audit import audit_public_tree
from nebula_public.bundle import create_bundle
from nebula_public.manifest import build_manifest, verify_manifest
from nebula_public.report import build_release_report


class SpecialFileTests(unittest.TestCase):
    def make_tree(self, root):
        root.mkdir()
        (root / "docs").mkdir()
        for name in ("README.md", "pyproject.toml", "docs/PUBLIC_SCOPE.md"):
            (root / name).write_text("fixture", encoding="utf-8")

    def special_mode(self, special, mode):
        """Model POSIX file types on Windows without opening a device or pipe."""
        original_stat = Path.stat

        def fake_stat(path, *args, **kwargs):
            if path == special:
                return SimpleNamespace(
                    st_mode=mode | 0o600, st_size=0, st_file_attributes=0,
                )
            return original_stat(path, *args, **kwargs)

        return patch.object(Path, "stat", fake_stat)

    def assert_special_blocked(self, root, special, manifest):
        relative = special.relative_to(root).as_posix()
        audit = audit_public_tree(root)
        self.assertFalse(audit.ok)
        self.assertEqual(audit.checked_files, 3)
        self.assertEqual([(item.path, item.reason) for item in audit.violations], [
            (relative, "special filesystem entry"),
        ])
        report = build_release_report(root)
        self.assertFalse(report.ok)
        self.assertEqual(report.file_count, audit.checked_files)
        self.assertIn("special filesystem entry", report.to_markdown())
        for exclusions in ((), (special,)):
            with self.assertRaisesRegex(ValueError, "Special filesystem entries"):
                build_manifest(root, exclude=exclusions)
            with self.assertRaisesRegex(ValueError, "Special filesystem entries"):
                verify_manifest(root, manifest, exclude=exclusions)
        output = root.parent / "release.zip"
        for supplied_manifest in (None, manifest):
            with self.assertRaisesRegex(ValueError, "Public boundary"):
                create_bundle(root, output, manifest=supplied_manifest)
            self.assertFalse(output.exists())
        output.write_bytes(b"previous archive")
        try:
            for supplied_manifest in (None, manifest):
                with self.assertRaisesRegex(ValueError, "Public boundary"):
                    create_bundle(root, output, manifest=supplied_manifest, overwrite=True)
                self.assertEqual(output.read_bytes(), b"previous archive")
            self.assertEqual(list(root.parent.glob(".nebula-*.tmp")), [])
        finally:
            output.unlink()

    def test_special_modes_are_rejected_by_release_operations(self):
        for mode in (stat.S_IFIFO, stat.S_IFSOCK, stat.S_IFCHR, stat.S_IFBLK):
            with self.subTest(mode=mode), TemporaryDirectory() as temporary:
                root = Path(temporary).resolve() / "source"
                self.make_tree(root)
                special = root / "docs" / "stream"
                manifest = build_manifest(root, exclude=(special,))
                special.touch()
                with self.special_mode(special, mode):
                    self.assert_special_blocked(root, special, manifest)

    def test_special_entries_do_not_inherit_ignored_directory_exemptions(self):
        for name in (".git", ".pytest_cache", "__pycache__"):
            with self.subTest(name=name), TemporaryDirectory() as temporary:
                root = Path(temporary).resolve() / "source"
                self.make_tree(root)
                special = root / name
                manifest = build_manifest(root, exclude=(special,))
                special.touch()
                with self.special_mode(special, stat.S_IFIFO):
                    self.assert_special_blocked(root, special, manifest)

    def test_required_public_file_cannot_be_special(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary).resolve() / "source"
            self.make_tree(root)
            with self.special_mode(root / "README.md", stat.S_IFIFO):
                audit = audit_public_tree(root)
                self.assertFalse(audit.ok)
                self.assertEqual(audit.checked_files, 2)
                self.assertEqual([(item.path, item.reason) for item in audit.violations], [
                    ("README.md", "required public file is missing"),
                    ("README.md", "special filesystem entry"),
                ])

    def test_cli_statuses_and_existing_outputs_are_preserved(self):
        with TemporaryDirectory() as temporary:
            base = Path(temporary).resolve()
            root = base / "source"
            self.make_tree(root)
            special = root / "stream"
            manifest_path = base / "manifest.json"
            manifest_path.write_text(build_manifest(root, exclude=(special,)).to_json())
            special.touch()
            output = base / "existing-output"
            output.write_bytes(b"keep this output")
            cases = [
                (["verify"], 1),
                (["report"], 1),
                (["manifest"], 2),
                (["manifest", "--output", str(output), "--force"], 2),
                (["verify", "--manifest", str(manifest_path)], 2),
                (["report", "--manifest", str(manifest_path)], 2),
                (["bundle", "--output", str(output), "--force"], 2),
                (["bundle", "--output", str(output), "--force",
                  "--manifest", str(manifest_path)], 2),
            ]
            with self.special_mode(special, stat.S_IFIFO):
                for args, expected_status in cases:
                    with self.subTest(args=args):
                        stream = io.StringIO()
                        with redirect_stdout(stream):
                            status = main([*args, "--path", str(root)])
                        self.assertEqual(status, expected_status)
                        payload = json.loads(stream.getvalue())
                        self.assertFalse(payload["ok"])
                        self.assertIn("stream", stream.getvalue())
                        self.assertEqual(output.read_bytes(), b"keep this output")
                stream = io.StringIO()
                with redirect_stdout(stream):
                    status = main(["report", "--path", str(root), "--format", "markdown"])
                self.assertEqual(status, 1)
                self.assertIn("stream: special filesystem entry", stream.getvalue())
            self.assertEqual(list(base.glob(".nebula-*.tmp")), [])

    @unittest.skipUnless(hasattr(os, "mkfifo"), "POSIX named-pipe regression")
    def test_real_named_pipe_is_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "source"
            self.make_tree(root)
            special = root / "stream"
            manifest = build_manifest(root, exclude=(special,))
            os.mkfifo(special)
            self.assert_special_blocked(root, special, manifest)

    @unittest.skipUnless(os.name == "posix" and hasattr(socket, "AF_UNIX"),
                         "POSIX filesystem socket regression")
    def test_real_filesystem_socket_is_rejected(self):
        with TemporaryDirectory() as temporary:
            root = Path(temporary) / "source"
            self.make_tree(root)
            special = root / "stream"
            manifest = build_manifest(root, exclude=(special,))
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
                listener.bind(str(special))
                self.assert_special_blocked(root, special, manifest)


if __name__ == "__main__":
    unittest.main()
