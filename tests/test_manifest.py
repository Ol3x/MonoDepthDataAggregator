from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from ds_utils.manifest import create_manifest, iter_samples, main, verify_manifest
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
            self.assertEqual(create_manifest(roots, {})["samples"], [])
            self.publish(root, "new")
            verify_manifest(manifest, roots)
            with ZipFile(later, "a") as archive:
                archive.comment = b"changed bytes"
            with self.assertRaisesRegex(ValueError, "checksum changed"):
                verify_manifest(manifest, roots)
            earlier.unlink()
            with self.assertRaises(FileNotFoundError):
                verify_manifest(manifest, roots)

    def test_iter_samples_preserves_signed_rays_and_optional_masks(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            roots = {"test": root}
            path = self.publish(root, "rear")
            fields = {
                "rgb": np.zeros((1, 2, 3), dtype=np.float32),
                "rays": np.array([[[0, 0, -1], [1, 0, 0]]], dtype=np.float32),
                "range_m": np.array([[4, 7]], dtype=np.float32),
                "geometry_valid": np.array([[True, True]]),
                "source_observed": np.array([[True, False]]),
                "depth_filled": np.array([[False, True]]),
            }
            with ZipFile(path, "a") as archive:
                for field, array in fields.items():
                    with archive.open(field + ".npy", "w") as member:
                        np.save(member, array, allow_pickle=False)
            manifest = create_manifest(roots, {}, True)
            (metadata, arrays), = iter_samples(manifest, roots)
            self.assertEqual(metadata["source_id"], "rear")
            self.assertEqual(arrays.keys(), fields.keys())
            for field, array in fields.items():
                np.testing.assert_array_equal(arrays[field], array)
            with ZipFile(path, "a") as archive:
                archive.comment = b"new bytes"
            with self.assertRaisesRegex(ValueError, "checksum changed"):
                next(iter_samples(manifest, roots))

    def test_iter_samples_rejects_incomplete_archive_even_when_hash_matches(self):
        with TemporaryDirectory() as directory:
            roots = {"test": Path(directory)}
            self.publish(roots["test"], "missing-arrays")
            manifest = create_manifest(roots, {}, True)
            with self.assertRaisesRegex(ValueError, "missing"):
                next(iter_samples(manifest, roots))

    def test_replay_detects_newly_selected_source_while_frozen_manifest_verifies(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            self.publish(root, "original")
            document = create_manifest({"test": root}, {Scope("test"): True})
            manifest = root / "manifest.json"
            manifest.write_text(json.dumps(document))
            with patch("config.dataset_paths", {"test": {"std": root}}), patch(
                "sys.argv", ["manifest", "--replay", str(manifest)]
            ), patch("sys.stdout"), patch("sys.stderr") as errors:
                main()
                self.publish(root, "additional")
                verify_manifest(document, {"test": root})
                with self.assertRaises(SystemExit) as caught:
                    main()
                self.assertEqual(caught.exception.code, 1)
                self.assertIn("current selection differs", str(errors.write.call_args))

    def test_fails_closed_on_unreadable_catalog(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "broken.zip").write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "broken.zip"):
                create_manifest({"test": root}, {})
