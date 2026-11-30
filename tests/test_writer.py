from concurrent.futures import ThreadPoolExecutor
import io
import json
import multiprocessing
import os
from pathlib import Path
import stat
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from ds_utils import writer
from ds_utils.storage import (
    StoragePreflightError, _Mount, _mount_id, _open_directory, _read_mounts, preflight_output,
)
from ds_utils.writer import SampleConflictError, SampleWriteError, write_sample


_EXPECTED_FILENAME = "fc23b3493c6d7c1b92f11559610291629c9a7ac208e4212b66f3631a13aff4f5.zip"


def _exit_during_archive(stream, metadata, arrays):
    stream.write(b"partial archive")
    stream.flush()
    os._exit(47)


def _interrupt_write(options, after_link):
    if after_link:
        fsync = os.fsync

        def interrupt_directory_sync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                os._exit(47)
            fsync(fd)

        with patch("ds_utils.writer.os.fsync", side_effect=interrupt_directory_sync):
            write_sample(**options)
    else:
        with patch("ds_utils.writer._write_archive", side_effect=_exit_during_archive):
            write_sample(**options)


@unittest.skipUnless(sys.platform == "linux", "requires Linux anonymous file publication")
class SampleWriterTests(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name).resolve()
        self.raw = self.root / "raw"
        self.output = self.root / "std"
        self.raw.mkdir()
        self.output.mkdir()
        self.source = self.raw / "fixture.bin"
        self.source.write_bytes(b"synthetic source")
        with _open_directory(self.output) as fd:
            mount = _read_mounts()[_mount_id(fd)]
        self.metadata = {
            "dataset": "synthetic",
            "release": "v0",
            "source_id": "scene/0001",
            "source_path": "fixture.bin",
            "hierarchy": ["train", "scene"],
            "intrinsics": {"fx": 3, "fy": 2, "cx": 0, "cy": 0},
            "adapter_version": "fixture-1",
            "preprocessing": {"seed": 0, "rectified": True},
        }
        self.arrays = {
            "rgb": np.array([[[1, 0, 0], [0, 1, 0]], [[0, 0, 1], [1, 1, 1]]], dtype=np.float32),
            "range_m": np.array([[6, np.sqrt(40)], [np.nan, 7]], dtype=np.float32),
            "rays": np.array(
                [[[0, 0, 1], np.array([1, 0, 3]) / np.sqrt(10)],
                 [np.array([0, 1, 2]) / np.sqrt(5), np.array([2, 3, 6]) / 7]],
                dtype=np.float32,
            ),
            "geometry_valid": np.array([[True, True], [False, True]]),
            "source_observed": np.array([[True, True], [True, False]]),
            "depth_filled": np.array([[False, False], [False, True]]),
        }
        self.options = {
            "destination": self.output,
            "raw_roots": [self.raw],
            "expected_mount": mount.target,
            "expected_source": mount.source,
            "expected_mount_root": mount.root,
            "metadata": self.metadata,
            **self.arrays,
        }

    def write(self, **overrides):
        return write_sample(**(self.options | overrides))

    def test_round_trip_preserves_geometry_masks_and_source_hierarchy(self):
        path = self.write()
        self.assertEqual(path, self.output / _EXPECTED_FILENAME)
        with ZipFile(path) as archive:
            self.assertCountEqual(archive.namelist(), ["metadata.json", *(n + ".npy" for n in self.arrays)])
            self.assertEqual(json.loads(archive.read("metadata.json")), self.metadata | {"schema_version": 1})
            self.assertIsNone(archive.testzip())
            decoded = {
                field: np.load(io.BytesIO(archive.read(field + ".npy")), allow_pickle=False)
                for field in self.arrays
            }
        for field, values in decoded.items():
            self.assertEqual(values.dtype.str, self.arrays[field].dtype.newbyteorder("<").str)
            np.testing.assert_array_equal(values, self.arrays[field])
        point_map = decoded["range_m"][..., None] * decoded["rays"]
        np.testing.assert_allclose(point_map[1, 1], [2, 3, 6], atol=1e-6)
        np.testing.assert_allclose(point_map[0, 1], [2, 0, 6], atol=1e-6)
        self.assertTrue(np.isnan(point_map[1, 0]).all())
        self.assertEqual(self.source.read_bytes(), b"synthetic source")

    def test_round_trip_without_intrinsics_preserves_non_pinhole_rays(self):
        metadata = self.metadata.copy()
        del metadata["intrinsics"]
        metadata["preprocessing"] = {}
        rays = np.array(
            [[[0, 0, -1], [0, 1, 0]], [[0.8, 0, -0.6], [0, 0, 1]]],
            dtype=np.float32,
        )
        ranges = np.array([[2, 3], [np.nan, 4]], dtype=np.float32)
        options = {"metadata": metadata, "rays": rays, "range_m": ranges}
        path = self.write(**options)
        self.assertEqual(path.name, _EXPECTED_FILENAME)
        self.assertEqual(self.write(**options), path)
        with ZipFile(path) as archive:
            self.assertEqual(json.loads(archive.read("metadata.json")), metadata | {"schema_version": 1})
            decoded_rays = np.load(io.BytesIO(archive.read("rays.npy")), allow_pickle=False)
            decoded_ranges = np.load(io.BytesIO(archive.read("range_m.npy")), allow_pickle=False)
            valid = np.load(io.BytesIO(archive.read("geometry_valid.npy")), allow_pickle=False)
        np.testing.assert_array_equal(decoded_rays, rays)
        np.testing.assert_array_equal(valid, self.arrays["geometry_valid"])
        points = decoded_ranges[..., None] * decoded_rays
        np.testing.assert_array_equal(points[valid], [[0, 0, -2], [0, 3, 0], [0, 0, 4]])
        self.assertTrue(np.isnan(points[~valid]).all())

    def test_retry_preserves_inode_and_normalizes_array_layout_and_json_order(self):
        first = self.write()
        inode = first.stat().st_ino
        swapped_arrays = {
            name: np.asfortranarray(value, dtype=value.dtype.newbyteorder(">"))
            for name, value in self.arrays.items()
        }
        metadata = self.metadata | {"preprocessing": {"rectified": True, "seed": 0}}
        self.assertEqual(self.write(metadata=metadata, **swapped_arrays), first)
        self.assertEqual(first.stat().st_ino, inode)
        self.assertEqual(list(self.output.iterdir()), [first])

    def test_new_release_has_a_distinct_name_and_optional_masks_are_omitted(self):
        first = self.write()
        second = self.write(
            metadata=self.metadata | {"release": "v2", "hierarchy": []},
            source_observed=None,
            depth_filled=None,
        )
        self.assertNotEqual(first, second)
        with ZipFile(second) as archive:
            self.assertNotIn("source_observed.npy", archive.namelist())
            self.assertNotIn("depth_filled.npy", archive.namelist())
            self.assertEqual(json.loads(archive.read("metadata.json"))["hierarchy"], [])

    def test_conflicts_preserve_existing_bytes_even_for_same_size_corruption(self):
        path = self.write()
        original = path.read_bytes()
        with self.assertRaises(SampleConflictError):
            self.write(metadata=self.metadata | {"hierarchy": ["test", "scene"]})
        with self.assertRaises(SampleConflictError):
            self.write(rgb=np.zeros_like(self.arrays["rgb"]))
        self.assertEqual(path.read_bytes(), original)
        corrupt = b"X" + original[1:]
        path.write_bytes(corrupt)
        with self.assertRaises(SampleConflictError):
            self.write()
        self.assertEqual(path.read_bytes(), corrupt)

    def test_preexisting_symlink_is_a_conflict_and_does_not_touch_raw(self):
        path = self.output / _EXPECTED_FILENAME
        path.symlink_to(self.source)
        with self.assertRaises(SampleConflictError):
            self.write()
        self.assertTrue(path.is_symlink())
        self.assertEqual(self.source.read_bytes(), b"synthetic source")

    def test_invalid_metadata_and_arrays_do_not_publish(self):
        cases = {
            "source_path": ("../escape", "/absolute", "raw//nonnormalized", ".", "file/"),
            "dataset": ("", " ", 7),
            "hierarchy": ("scene", [None]),
            "intrinsics": (None, {}, self.metadata["intrinsics"] | {"fx": -1}, self.metadata["intrinsics"] | {"cy": True}),
            "preprocessing": ({"threshold": np.nan}, {"nested": {1: "key"}}, {"crop": (1, 2)}),
        }
        for field, invalid_values in cases.items():
            for value in invalid_values:
                with self.subTest(field=field, value=value), self.assertRaisesRegex(ValueError, field):
                    self.write(metadata=self.metadata | {field: value})
        incomplete = self.metadata.copy()
        del incomplete["source_path"]
        for metadata in (incomplete, self.metadata | {"schema_version": 2}):
            with self.subTest(metadata=metadata), self.assertRaisesRegex(ValueError, "metadata"):
                self.write(metadata=metadata)
        with self.assertRaisesRegex(ValueError, "range_m"):
            self.write(range_m=np.zeros_like(self.arrays["range_m"]))
        self.assertEqual(list(self.output.iterdir()), [])

    def test_preflight_rejects_wrong_mount_raw_overlap_and_missing_output(self):
        missing = self.root / "missing"
        for overrides, error in (
            ({"expected_source": "wrong-source"}, "Expected mount"),
            ({"destination": self.raw}, "overlaps raw"),
            ({"destination": missing}, "must already exist"),
        ):
            with self.subTest(overrides=overrides), self.assertRaisesRegex(StoragePreflightError, error):
                self.write(**overrides)
        self.assertFalse(missing.exists())
        self.assertEqual(list(self.output.iterdir()), [])
        self.assertEqual(list(self.raw.iterdir()), [self.source])

    def test_flat_publication_leaves_unrelated_nested_mount_alone(self):
        sibling = self.output / "other"
        sibling.mkdir()
        sentinel = sibling / "untouched"
        sentinel.write_bytes(b"other filesystem")
        mounts = _read_mounts()
        mounts[-1] = _Mount(sibling, "/dev/other", Path("/"), "1:2")

        with patch("ds_utils.storage._read_mounts", return_value=mounts):
            identity = {key: self.options[key] for key in (
                "raw_roots", "expected_mount", "expected_source", "expected_mount_root",
            )}
            with self.assertRaisesRegex(StoragePreflightError, "contains a nested mount"):
                preflight_output(self.output, minimum_free_bytes=1, **identity)
            published = self.write()
            self.assertEqual(self.write(), published)

        self.assertEqual(published.name, _EXPECTED_FILENAME)
        with ZipFile(published) as archive:
            self.assertIsNone(archive.testzip())
        self.assertEqual(sentinel.read_bytes(), b"other filesystem")
        self.assertEqual(list(sibling.iterdir()), [sentinel])

    def test_preflight_rejects_mount_at_archive_path(self):
        path = self.output / _EXPECTED_FILENAME
        path.write_bytes(b"mounted entry")
        mounts = _read_mounts()
        mounts[-1] = _Mount(path, "/dev/other", Path("/archive"), "1:2")
        with (
            patch("ds_utils.storage._read_mounts", return_value=mounts),
            patch("ds_utils.writer._write_archive") as write_archive,
        ):
            with self.assertRaisesRegex(StoragePreflightError, "intersects a nested mount"):
                self.write()
            write_archive.assert_not_called()
        self.assertEqual(path.read_bytes(), b"mounted entry")

    def test_retry_rejects_archive_on_a_mount_appearing_after_preflight(self):
        path = self.write()
        original = path.read_bytes()

        def mount_id(fd):
            if os.path.samestat(os.fstat(fd), path.stat()):
                return -1
            return _mount_id(fd)

        with patch("ds_utils.writer._mount_id", side_effect=mount_id):
            with self.assertRaisesRegex(StoragePreflightError, "is on another mount"):
                self.write()
        self.assertEqual(path.read_bytes(), original)

    def test_replaced_destination_is_detected_before_publication(self):
        old_output = self.raw / "old-std"
        write_archive = writer._write_archive

        def replace_directory(*args):
            write_archive(*args)
            self.output.rename(old_output)
            self.output.mkdir()

        with patch("ds_utils.writer._write_archive", side_effect=replace_directory):
            with self.assertRaisesRegex(StoragePreflightError, "changed during the write"):
                self.write()
        self.assertEqual(list(old_output.iterdir()), [])
        self.assertEqual(list(self.output.iterdir()), [])

    def test_move_after_link_does_not_report_a_path_in_the_replacement_directory(self):
        published = self.root / "moved"
        original_sync = os.fsync

        def move_after_directory_sync(fd):
            original_sync(fd)
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                self.output.rename(published)
                self.output.mkdir()

        with patch("ds_utils.writer.os.fsync", side_effect=move_after_directory_sync):
            with self.assertRaisesRegex(StoragePreflightError, "changed during the write"):
                self.write()
        self.assertEqual(list(self.output.iterdir()), [])
        with ZipFile(published / _EXPECTED_FILENAME) as archive:
            self.assertIsNone(archive.testzip())

    def test_replaced_archive_after_sync_is_reported_on_publish_and_retry(self):
        original_sync = os.fsync

        for already_published in (False, True):
            with self.subTest(already_published=already_published):
                output = self.root / f"std-{already_published}"
                output.mkdir()
                path = output / _EXPECTED_FILENAME
                displaced = output / "displaced.zip"

                def replace_after_sync(fd):
                    original_sync(fd)
                    if stat.S_ISDIR(os.fstat(fd).st_mode):
                        path.rename(displaced)
                        path.write_bytes(b"replacement")

                if already_published:
                    self.write(destination=output)
                with (
                    patch("ds_utils.writer.os.fsync", side_effect=replace_after_sync),
                    self.assertRaisesRegex(StoragePreflightError, "archive.*changed during"),
                ):
                    self.write(destination=output)
                self.assertEqual(path.read_bytes(), b"replacement")
                with ZipFile(displaced) as archive:
                    self.assertIsNone(archive.testzip())

    def test_process_exit_before_and_after_link_recovers_by_retry(self):
        for after_link in (False, True):
            with self.subTest(after_link=after_link):
                root = self.root / str(after_link)
                root.mkdir()
                options = self.options | {"destination": root}
                process = multiprocessing.get_context("fork").Process(
                    target=_interrupt_write, args=(options, after_link)
                )
                process.start()
                try:
                    process.join(timeout=5)
                    self.assertEqual(process.exitcode, 47)
                finally:
                    if process.is_alive():
                        process.kill()
                        process.join(timeout=5)
                    process.close()
                archive = root / _EXPECTED_FILENAME
                self.assertEqual(list(root.iterdir()), [archive] if after_link else [])
                if after_link:
                    with ZipFile(archive) as loaded:
                        self.assertIsNone(loaded.testzip())
                    original_inode = archive.stat().st_ino
                self.assertEqual(write_sample(**options), archive)
                if after_link:
                    self.assertEqual(archive.stat().st_ino, original_inode)

    def test_sync_error_is_reported_and_retry_completes_publication(self):
        original_sync = os.fsync

        def fail_directory_sync(fd):
            if stat.S_ISDIR(os.fstat(fd).st_mode):
                raise OSError("injected sync failure")
            original_sync(fd)

        with patch("ds_utils.writer.os.fsync", side_effect=fail_directory_sync):
            with self.assertRaisesRegex(SampleWriteError, "injected sync failure"):
                self.write()
        path = self.output / _EXPECTED_FILENAME
        inode = path.stat().st_ino
        self.assertEqual(self.write(), path)
        self.assertEqual(path.stat().st_ino, inode)

    def test_concurrent_identical_writers_publish_only_one_archive(self):
        ready = Barrier(4, timeout=5)
        link = os.link

        def publish_together(*args, **kwargs):
            ready.wait()
            return link(*args, **kwargs)

        with patch("ds_utils.writer.os.link", side_effect=publish_together):
            with ThreadPoolExecutor(max_workers=4) as pool:
                paths = list(pool.map(lambda _: self.write(), range(4), timeout=10))
        self.assertEqual(paths, [self.output / _EXPECTED_FILENAME] * 4)
        self.assertEqual(list(self.output.iterdir()), paths[:1])
        with ZipFile(paths[0]) as archive:
            self.assertIsNone(archive.testzip())
