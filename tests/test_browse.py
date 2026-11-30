import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from ds_utils.browse import published_samples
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
            samples = list(published_samples(
                root, "hypersim", report_error=lambda path, exc: errors.append(path.name)
            ))
        self.assertCountEqual(errors, ["broken.zip", "future.zip", "linked.zip"])
        self.assertEqual(len(samples), 1)
        self.assertEqual(samples[0].hierarchy, ("scene", "camera"))
        self.assertEqual(samples[0].release, "example release")
        self.assertEqual(samples[0].source_id, "opaque ID")
        self.assertEqual(samples[0].path.name, name)
