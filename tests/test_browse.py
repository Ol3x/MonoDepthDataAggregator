import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import numpy as np

from ds_utils import browse
from ds_utils.writer import _archive_metadata


def _sample_path(root, name):
    return root / "00" / "00" / "00" / "00" / name


def _save_sample(path, metadata, arrays=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    np.savez(path, metadata=np.asarray(metadata), **(arrays or {}))


class BrowseTests(unittest.TestCase):
    def test_metadata_scan_preserves_hierarchy_and_reports_bad_samples(self):
        metadata = {
            "dataset": "hypersim", "release": "example release",
            "source_id": "opaque ID", "source_path": "images/frame.hdf5",
            "hierarchy": ["scene", "camera"], "adapter_version": "1",
            "preprocessing": {},
        }
        name, encoded = _archive_metadata(metadata)
        with TemporaryDirectory() as directory:
            root = Path(directory)
            _save_sample(_sample_path(root, name), encoded.decode("ascii"))
            broken = root / "a" / "b" / "c" / "d" / "broken.npz"
            broken.parent.mkdir(parents=True)
            broken.write_text("bad NPZ")
            future_meta = json.dumps({"schema_version": 3, **metadata})
            future_name, _ = _archive_metadata(metadata)
            future = root / "f" / "u" / "t" / "u" / future_name
            future.parent.mkdir(parents=True)
            _save_sample(future, future_meta)
            linked_name, _ = _archive_metadata(metadata | {"source_id": "linked"})
            linked = _sample_path(root, linked_name)
            linked.parent.mkdir(parents=True, exist_ok=True)
            linked.symlink_to(_sample_path(root, name))
            errors = []
            samples = list(browse.published_samples(
                root, "hypersim", report_error=lambda path, exc: errors.append(path.name)
            ))
        self.assertCountEqual(errors, ["broken.npz", name, linked_name])
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0].hierarchy, ("scene", "camera"))
        self.assertEqual(samples[0].release, "example release")
        self.assertEqual(samples[0].source_id, "opaque ID")
        self.assertEqual(samples[0].path.name, name)
        self.assertEqual(len(samples[0].path.relative_to(root).parts), 5)

    def test_preview_reads_npz_and_rejects_replaced_sample(self):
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
            path = _sample_path(root, name)
            _save_sample(path, encoded.decode("ascii"), arrays)
            sample, = browse.published_samples(root, "hypersim", report_error=self.fail)
            loaded = browse.read_published_preview(sample, "hypersim")
            np.testing.assert_array_equal(loaded["rays"], arrays["rays"])

            other = path.rename(root / "outside-catalog.npz")
            path.symlink_to(other)
            with self.assertRaisesRegex(ValueError, "Cannot preview"):
                browse.read_published_preview(sample, "hypersim")

            path.unlink()
            _, changed = _archive_metadata(dict(metadata, hierarchy=["changed scene"]))
            _save_sample(path, changed.decode("ascii"), arrays)
            with self.assertRaisesRegex(ValueError, "Cannot preview"):
                browse.read_published_preview(sample, "hypersim")


if __name__ == "__main__":
    unittest.main()
