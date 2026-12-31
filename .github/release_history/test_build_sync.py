import contextlib
import io
import sys
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from . import __main__, daily
from .inventory import InventoryError, cache_archive, git
from .snapshot import extracted


class BuildSyncTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.checkout = root / "checkout"
        self.remote = root / "remote.git"
        self.cache = root / "cache"
        self.output = root / "github-output"
        git(root, "init", "--initial-branch=import", str(self.checkout))
        git(self.checkout, "config", "user.name", "Test")
        git(self.checkout, "config", "user.email", "test@example.invalid")
        (self.checkout / "source").write_bytes(b"old")
        self.commit("First release")
        git(self.checkout, "tag", "live.2026.01.01")
        git(root, "clone", "--bare", str(self.checkout), str(self.remote))
        git(self.checkout, "remote", "add", "origin", str(self.remote))
        self.overlay = {
            ".github/workflows/live555-sync-upstream.yml": b"name: Sync\n",
            ".github/workflows/live555-build-current.yml": b"name: Build\n",
            ".github/workflows/live555-build-raspberry-pi.yml": b"name: Build on Raspberry Pi\n",
            ".github/build/win32config.msvc": b"C_COMPILER = cl\n",
            ".github/build/config.mingw": b"C_COMPILER = gcc\n",
            ".github/build/README.md": b"# Build instructions\n",
        }
        for path, content in self.overlay.items():
            target = self.checkout / path
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(content)
        self.commit("Install automation")
        git(self.checkout, "push", "origin", "import")
        git(self.remote, "config", "user.name", "Test")
        git(self.remote, "config", "user.email", "test@example.invalid")

    def commit(self, message):
        git(self.checkout, "add", "--all")
        git(self.checkout, "commit", "-m", message)

    @contextlib.contextmanager
    def snapshot(self, release, contents):
        payload = io.BytesIO()
        with tarfile.open(fileobj=payload, mode="w:gz") as archive:
            for name, content in contents.items():
                member = tarfile.TarInfo(f"live/{name}")
                member.size = len(content)
                archive.addfile(member, io.BytesIO(content))
        digest = cache_archive(self.cache, lambda stream: stream.write(payload.getvalue()))
        entry = {"date": release, "source": {"url": "https://example.invalid/release.tar.gz"}, "sha256": digest}
        with extracted(self.cache, entry, daily=True) as files:
            yield entry, files

    def invoke_sync(self, release, contents):
        argv = ["release_history", "sync-upstream", "--github-output", str(self.output)]
        with (patch.object(sys, "argv", argv),
              patch.object(Path, "cwd", return_value=self.checkout),
              patch.object(daily, "latest_snapshot", side_effect=lambda *a, **kw: self.snapshot(release, contents)),
              contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
            return __main__.main()

    def advance_remote(self):
        previous = git(self.remote, "rev-parse", "import").decode().strip()
        later = git(self.remote, "commit-tree", "import^{tree}", "-p", previous, "-m", "Concurrent update")
        git(self.remote, "update-ref", "refs/heads/import", later.decode().strip(), previous)
        return previous

    def test_published_sha_survives_a_later_branch_update_and_tag_stays_source_only(self):
        published = []
        push = daily.push_import

        def push_then_advance(*args):
            push(*args)
            published.append(self.advance_remote())

        with patch.object(daily, "push_import", side_effect=push_then_advance):
            self.assertEqual(self.invoke_sync("2026.02.01", {"source": b"new"}), 0)
        self.assertEqual(self.output.read_text(encoding="ascii"), f"published_sha={published[0]}\n")
        self.assertNotEqual(git(self.remote, "rev-parse", "import").decode().strip(), published[0])
        self.assertEqual(git(self.remote, "rev-parse", f"{published[0]}^2"),
                         git(self.remote, "rev-parse", "live.2026.02.01"))
        self.assertEqual(git(self.remote, "ls-tree", "-r", "--name-only", "live.2026.02.01"), b"source\n")
        for path, content in self.overlay.items():
            self.assertEqual(git(self.remote, "show", f"{published[0]}:{path}"), content)

    def test_no_op_and_rejected_push_do_not_emit_an_output(self):
        self.assertEqual(self.invoke_sync("2026.01.01", {"source": b"old"}), 0)
        self.assertFalse(self.output.exists())
        self.advance_remote()
        before = git(self.remote, "show-ref")
        self.assertEqual(self.invoke_sync("2026.02.01", {"source": b"new"}), 1)
        self.assertFalse(self.output.exists())
        self.assertEqual(git(self.remote, "show-ref"), before)

    def test_unexpected_workflow_is_not_preserved(self):
        (self.checkout / ".github/workflows/other.yml").write_text("name: Other\n", encoding="ascii")
        self.commit("Add unexpected workflow")
        with self.snapshot("2026.02.01", {"source": b"new"}) as (entry, files):
            with self.assertRaisesRegex(InventoryError, "trusted sync files"):
                daily.stage_import(self.checkout, entry, files)

    def test_archive_cannot_supply_trusted_build_files(self):
        for path, error in (
            (".github/workflows/live555-build-current.yml", "GitHub workflow path"),
            (".github/workflows/live555-build-raspberry-pi.yml", "GitHub workflow path"),
            (".GitHub/Build/WIN32CONFIG.MSVC", "reserved build tooling path"),
            (".github/build/win32config.msvc/file", "reserved build tooling path"),
            (".github/build/config.mingw", "reserved build tooling path"),
            (".github/build/README.md", "reserved build tooling path"),
        ):
            with self.subTest(path=path), self.assertRaisesRegex(InventoryError, error):
                with self.snapshot("2026.02.01", {path: b"untrusted", "source": b"new"}):
                    self.fail("reserved path passed preflight")
