import io
import json
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from zipfile import ZipFile

import numpy as np

from ds_utils.migrate_samples import migrate_dataset
from ds_utils.preview import read_preview_arrays
from ds_utils.storage import _mount_id, _open_directory, _read_mounts
from ds_utils.writer import _json_bytes


class SampleMigrationTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.raw = root / "raw"
        self.std = root / "std"
        self.raw.mkdir()
        self.std.mkdir()
        self.source = self.raw / "fixture.bin"
        self.source.write_bytes(b"immutable source")
        with _open_directory(self.std) as fd:
            self.mount = _read_mounts()[_mount_id(fd)]
        self.metadata = {
            "dataset": "fixture", "release": "v1", "source_id": "scene/frame",
            "source_path": "fixture.bin", "hierarchy": ["scene"],
            "adapter_version": "1", "preprocessing": {},
        }
        self.arrays = {
            "rgb": np.array([[[0.25, 0.5, 0.75]]], dtype=np.float32),
            "range_m": np.array([[2]], dtype=np.float32),
            "rays": np.array([[[0, 0, 1]]], dtype=np.float32),
            "geometry_valid": np.array([[True]], dtype=bool),
        }

    def write_legacy(self, *, schema_version=1):
        identity = [self.metadata[name] for name in ("dataset", "release", "source_id")]
        name = sha256(_json_bytes(identity)).hexdigest() + ".zip"
        path = self.std / name
        encoded = json.dumps(
            {"schema_version": schema_version, **self.metadata},
            sort_keys=True, separators=(",", ":"),
        ).encode("ascii")
        with ZipFile(path, "w") as archive:
            archive.writestr("metadata.json", encoded)
            for field, array in self.arrays.items():
                stream = io.BytesIO()
                np.save(stream, array, allow_pickle=False)
                archive.writestr(field + ".npy", stream.getvalue())
        return path

    def migrate(self, *, delete_legacy=True):
        return migrate_dataset(
            "fixture", {"std": self.std}, (self.raw,),
            expected_mount=self.mount.target,
            expected_source=self.mount.source,
            expected_mount_root=self.mount.root,
            delete_legacy=delete_legacy,
        )

    def test_migration_roundtrips_arrays_and_deletes_only_after_verification(self):
        legacy = self.write_legacy()
        count, _ = self.migrate()
        self.assertEqual(count, 1)
        self.assertFalse(legacy.exists())
        (path,) = self.std.rglob("*.npz")
        self.assertEqual(len(path.relative_to(self.std).parts), 5)
        loaded = read_preview_arrays(path)
        for field, expected in self.arrays.items():
            np.testing.assert_array_equal(loaded[field], expected)
        self.assertEqual(self.source.read_bytes(), b"immutable source")

    def test_invalid_legacy_sample_is_preserved(self):
        legacy = self.write_legacy(schema_version=9)
        with self.assertRaisesRegex(ValueError, "schema v1"):
            self.migrate(delete_legacy=True)
        self.assertTrue(legacy.exists())
        self.assertEqual(list(self.std.rglob("*.npz")), [])


if __name__ == "__main__":
    unittest.main()
