from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

from ds_utils.manifest import create_manifest, verify_manifest
from ds_utils.selection import Scope
from ds_utils.writer import _archive_metadata


class ManifestTests(unittest.TestCase):
    @staticmethod
    def publish(root, source_id):
        name, metadata = _archive_metadata({
            "dataset": "test", "release": "release", "hierarchy": ["scene"],
            "source_id": source_id, "source_path": source_id, "adapter_version": "1",
            "preprocessing": {},
        })
        path = root / name
        with ZipFile(path, "w") as archive:
            archive.writestr("metadata.json", metadata)
        return path

    def test_stable_order_projection_and_independent_verification(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            later = self.publish(root, "z")
            earlier = self.publish(root, "a")
            roots = {"test": root}
            rules = {Scope("test"): True}
            manifest = create_manifest(roots, rules)
            self.assertEqual(
                [(item["source_id"], item["sha256"]) for item in manifest["samples"]],
                [(name, sha256(path.read_bytes()).hexdigest())
                 for name, path in (("a", earlier), ("z", later))],
            )
            self.assertEqual(manifest, create_manifest(roots, rules))
            fallback = create_manifest(roots, {}, default_include=True)
            self.assertEqual([item["source_id"] for item in fallback["samples"]], ["a", "z"])
            self.assertEqual(create_manifest(roots, {}), {"version": 1, "samples": []})
            self.publish(root, "new")
            verify_manifest(manifest, roots)
            with ZipFile(later, "a") as archive:
                archive.comment = b"changed bytes"
            with self.assertRaisesRegex(ValueError, "checksum changed"):
                verify_manifest(manifest, roots)
            earlier.unlink()
            with self.assertRaises(FileNotFoundError):
                verify_manifest(manifest, roots)

    def test_fails_closed_on_unreadable_catalog(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "broken.zip").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "broken.zip"):
                create_manifest({"test": root}, {})
