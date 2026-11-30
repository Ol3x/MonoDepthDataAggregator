import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ds_utils.storage import StoragePreflightError, preflight_output


@unittest.skipUnless(sys.platform == "linux", "requires Linux directory and mount semantics")
class StoragePreflightTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.disk = self.root / "data disk\u00a0"
        self.disk.mkdir()
        self.raw = self.disk / "raw"
        self.raw.mkdir()
        self.destination = self.disk / "std" / "dataset"
        self.mountinfo = self.root / "mountinfo"
        self.mounts = {}
        self.records = []
        self.add_mount(20, 0, "1:1", "/", self.root, "/dev/system")
        self.add_mount(21, 20, "1:2", "/", self.disk, "/dev/data")
        for patcher in (
            patch("ds_utils.storage._MOUNTINFO", self.mountinfo),
            patch("ds_utils.storage._mount_id", self.mount_id),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def add_mount(self, mount_id, parent_id, device, root, target, source):
        self.mounts[target] = mount_id
        escaped_target = str(target).translate({32: r"\040", 9: r"\011", 10: r"\012", 92: r"\134"})
        self.records.append(
            f"{mount_id} {parent_id} {device} {root} {escaped_target} rw - ext4 {source} rw"
        )

    def mount_id(self, directory_fd):
        opened_path = Path(os.readlink(f"/proc/self/fd/{directory_fd}"))
        for parent in (opened_path, *opened_path.parents):
            if parent in self.mounts:
                return self.mounts[parent]
        self.fail(f"Unexpected directory descriptor for {opened_path}")

    def check(self, **overrides):
        self.mountinfo.write_text("\n".join(self.records) + "\n", encoding="utf-8")
        options = {
            "destination": self.destination,
            "raw_roots": [self.raw],
            "expected_mount": self.disk,
            "expected_source": "/dev/data",
            "minimum_free_bytes": 1,
        }
        return preflight_output(**(options | overrides))

    def test_passes_for_both_output_roles_without_creating_any_directory(self):
        for role in ("std", "std_viz"):
            destination = self.disk / role / "dataset"
            with self.subTest(role=role):
                self.assertEqual(self.check(destination=destination), destination)
        self.assertEqual(set(self.disk.iterdir()), {self.raw})
        self.assertEqual(list(self.raw.iterdir()), [])

    def test_rejects_missing_mount_instead_of_falling_back_to_its_parent(self):
        self.disk.rename(self.root / "unmounted")
        with self.assertRaisesRegex(StoragePreflightError, "Expected mount"):
            self.check()
        self.assertFalse(self.disk.exists())

    def test_rejects_unexpected_source_and_filesystem_root_at_correct_mount_point(self):
        with self.assertRaisesRegex(StoragePreflightError, "Expected mount.*wanted-disk"):
            self.check(expected_source="/dev/wanted-disk")
        with self.assertRaisesRegex(StoragePreflightError, "Expected mount.*/wanted-subtree"):
            self.check(expected_mount_root="/wanted-subtree")

    def test_missing_destination_below_nested_mount_uses_the_nested_volume(self):
        nested = self.destination.parent
        nested.mkdir()
        self.add_mount(22, 21, "1:3", "/", nested, "/dev/nested")
        with self.assertRaisesRegex(StoragePreflightError, "Expected mount"):
            self.check()
        self.assertEqual(
            self.check(expected_mount=nested, expected_source="/dev/nested"),
            self.destination,
        )

    def test_rejects_an_output_tree_containing_a_nested_mount(self):
        nested = self.destination / "other"
        nested.mkdir(parents=True)
        self.add_mount(22, 21, "1:3", "/", nested, "/dev/nested")
        with self.assertRaisesRegex(StoragePreflightError, "contains a nested mount"):
            self.check()

    def test_rechecks_symlinks_and_all_raw_roots_in_both_directions(self):
        another_raw = self.disk / "another-raw"
        another_raw.mkdir()
        alias = self.disk / "alias"
        alias.symlink_to(self.disk)
        self.assertEqual(
            self.check(destination=alias / "safe", raw_roots=[self.raw, another_raw]),
            self.disk / "safe",
        )
        alias.unlink()
        alias.symlink_to(another_raw)
        for destination in (alias / "derived", self.disk):
            with self.subTest(destination=destination):
                with self.assertRaisesRegex(StoragePreflightError, "overlaps raw root"):
                    self.check(destination=destination, raw_roots=[self.raw, another_raw])
        self.assertEqual(list(another_raw.iterdir()), [])

    def test_rejects_symlink_loop_and_regular_file_as_destination(self):
        loop = self.disk / "loop"
        loop.symlink_to(loop)
        file = self.disk / "file"
        file.touch()
        for destination in (loop, file, file / "child"):
            with self.subTest(destination=destination):
                with self.assertRaises(StoragePreflightError):
                    self.check(destination=destination)

    def test_rejects_directory_redirected_between_resolution_and_open(self):
        parent = self.disk / "outputs"
        existing = parent / "std"
        existing.mkdir(parents=True)
        (self.raw / "std").mkdir()
        original_open = os.open

        def redirect(path, flags):
            if path == existing:
                parent.rename(self.disk / "old-outputs")
                parent.symlink_to(self.raw, target_is_directory=True)
            return original_open(path, flags)

        with patch("ds_utils.storage.os.open", side_effect=redirect):
            with self.assertRaisesRegex(StoragePreflightError, "changed while opening"):
                self.check(destination=existing / "dataset")

    def test_rejects_a_bind_alias_of_a_subdirectory_of_raw(self):
        alias = self.root / "alias"
        alias.mkdir()
        self.add_mount(22, 20, "1:2", "/raw/subdir", alias, "/dev/data")
        with self.assertRaisesRegex(StoragePreflightError, "overlaps raw root"):
            self.check(
                destination=alias / "derived",
                expected_mount=alias,
                expected_mount_root="/raw/subdir",
            )
        self.assertEqual(list(alias.iterdir()), [])

    def test_rejects_output_alias_of_a_mount_nested_under_raw(self):
        nested = self.raw / "nested"
        nested.mkdir()
        self.add_mount(22, 21, "1:1", "/shared", nested, "/dev/system")
        with self.assertRaisesRegex(StoragePreflightError, "overlaps raw root"):
            self.check(
                destination=self.root / "shared" / "derived",
                expected_mount=self.root,
                expected_source="/dev/system",
            )

    def test_reports_read_only_permissions_and_available_capacity(self):
        stats = SimpleNamespace(
            f_flag=0, f_bavail=2, f_bfree=100, f_frsize=1024, f_favail=10, f_files=20
        )
        with patch("ds_utils.storage.os.fstatvfs", return_value=stats):
            self.assertEqual(self.check(minimum_free_bytes=2048), self.destination)
            with self.assertRaisesRegex(StoragePreflightError, "2048 bytes available"):
                self.check(minimum_free_bytes=2049)
            stats.f_favail = 0
            with self.assertRaisesRegex(StoragePreflightError, "no available file entries"):
                self.check()
            stats.f_flag = os.ST_RDONLY
            with self.assertRaisesRegex(StoragePreflightError, "read-only"):
                self.check()
        with patch("ds_utils.storage.os.access", return_value=False):
            with self.assertRaisesRegex(StoragePreflightError, "write and search permission"):
                self.check()

    def test_rejects_invalid_input(self):
        for keywords in (
            {"destination": "relative"},
            {"raw_roots": [Path("relative")]},
            {"expected_mount": "relative"},
            {"expected_mount_root": "relative"},
            {"expected_source": ""},
            {"minimum_free_bytes": 0},
            {"minimum_free_bytes": True},
        ):
            with self.subTest(**keywords):
                with self.assertRaises(ValueError):
                    self.check(**keywords)
