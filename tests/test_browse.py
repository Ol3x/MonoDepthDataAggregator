import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import numpy as np

from ds_utils import browse
from ds_utils.writer import _archive_metadata


class BrowseTests(unittest.TestCase):
    def test_metadata_only_scan_preserves_hierarchy_and_reports_bad_archives(self):
        metadata = {
            "dataset": "hypersim",
            "release": "example release",
            "source_id": "opaque ID",
            "source_path": "images/frame.hdf5",
            "hierarchy": ["scene", "camera"],
            "adapter_version": "1",
            "preprocessing": {},
        }
        name, encoded = _archive_metadata(metadata)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            with ZipFile(root / name, "w") as archive:
                archive.writestr("metadata.json", encoded)
            (root / "broken.zip").write_text("bad ZIP")
            with ZipFile(root / "future.zip", "w") as archive:
                archive.writestr("metadata.json", json.dumps({"schema_version": 2}))
            (root / "linked.zip").symlink_to(name)
            (root / "notes.txt").touch()
            errors = []
            samples = list(browse.published_samples(
                root, "hypersim", report_error=lambda path, exc: errors.append(path.name)
            ))
        self.assertCountEqual(errors, ["broken.zip", "future.zip", "linked.zip"])
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0].hierarchy, ("scene", "camera"))
        self.assertEqual(samples[0].release, "example release")
        self.assertEqual(samples[0].source_id, "opaque ID")
        self.assertEqual(samples[0].path.name, name)

    def test_preview_rechecks_the_entry_found_during_scan(self):
        metadata = {
            "dataset": "hypersim", "release": "fixture", "source_id": "one",
            "source_path": "one.hdf5", "hierarchy": ["scene"],
            "adapter_version": "1", "preprocessing": {},
        }
        arrays = {
            "rgb": np.zeros((1, 1, 3), dtype=np.float32),
            "range_m": np.array([[7]], dtype=np.float32),
            "rays": np.array([[[0, 0, -1]]], dtype=np.float32),
            "geometry_valid": np.array([[True]]),
        }
        name, encoded = _archive_metadata(metadata)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            path = root / name
            with ZipFile(path, "w") as archive:
                archive.writestr("metadata.json", encoded)
                for field, array in arrays.items():
                    with archive.open(f"{field}.npy", "w") as member:
                        np.save(member, array, allow_pickle=False)
            sample, = browse.published_samples(root, "hypersim", report_error=self.fail)
            loaded = browse.read_published_preview(sample, "hypersim")
            np.testing.assert_array_equal(loaded["rays"], arrays["rays"])

            other = path.rename(root / "outside-catalog")
            path.symlink_to(other)
            with self.assertRaisesRegex(ValueError, "Cannot preview"):
                browse.read_published_preview(sample, "hypersim")

            path.unlink()
            _, changed = _archive_metadata(dict(metadata, hierarchy=["changed scene"]))
            with ZipFile(path, "w") as archive:
                archive.writestr("metadata.json", changed)
            with self.assertRaisesRegex(ValueError, "catalog identity changed"):
                browse.read_published_preview(sample, "hypersim")
