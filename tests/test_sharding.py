from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ds_utils.sharding import allocate_sample_shard, find_sample_path, open_sample_catalog
from ds_utils.storage import _mount_id, _open_directory, _read_mounts


class ShardingTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.raw = self.root / "raw"
        self.std = self.root / "std"
        self.raw.mkdir()
        self.std.mkdir()
        (self.raw / "source.bin").write_bytes(b"immutable")
        with _open_directory(self.std) as fd:
            mount = _read_mounts()[_mount_id(fd)]
        self.mount = mount

    def allocate(self, name):
        return allocate_sample_shard(
            self.std,
            name,
            raw_roots=[self.raw],
            expected_mount=self.mount.target,
            expected_source=self.mount.source,
            expected_mount_root=self.mount.root,
            minimum_free_bytes=1,
        )

    def test_interrupted_wipe_marker_survives_catalog_recovery(self):
        sample = self.std / "00" / "00" / "00" / "00" / ("a" * 64 + ".npz")
        with open_sample_catalog(self.std) as catalog:
            catalog.execute(
                "INSERT INTO samples(sample_name,relative_path,ordinal) VALUES (?,?,0)",
                (sample.name, sample.relative_to(self.std).as_posix()),
            )
            catalog.execute(
                "INSERT INTO curation_state(key,value) VALUES ('available','0')"
            )
        sample.parent.mkdir(parents=True)
        sample.write_bytes(b"sample")
        sample.unlink()
        with open_sample_catalog(self.std) as catalog:
            available = catalog.execute(
                "SELECT value FROM curation_state WHERE key='available'"
            ).fetchone()[0]
        self.assertEqual(available, "0")

    def test_leaf_cap_uses_numeric_fourth_level_directories(self):
        saturated = self.std / "00" / "00" / "00" / "00"
        saturated.mkdir(parents=True)
        for index in range(64):
            digest = "abcd" + f"{index:060x}"
            (saturated / f"{digest}.npz").write_bytes(b"existing sample")
        new_digest = "e" * 64
        new_name = new_digest + ".npz"

        with self.allocate(new_name) as (leaf, _):
            self.assertEqual(len(leaf.relative_to(self.std).parts), 4)
            self.assertEqual(leaf.relative_to(self.std).parts, ("00", "00", "00", "01"))

        self.assertEqual(len(list(saturated.glob("*.npz"))), 64)
        self.assertEqual(list(leaf.glob("*.npz")), [])

    def test_identity_lookup_finds_overflow_leaf_and_rejects_bad_names(self):
        digest = "0123456789abcdef" * 4
        leaf = self.std / "00" / "00" / "00" / "00"
        leaf.mkdir(parents=True)
        sample = leaf / f"{digest}.npz"
        sample.write_bytes(b"sample")
        self.assertEqual(find_sample_path(self.std, sample.name), sample)
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            find_sample_path(self.std, "../sample.zip")


if __name__ == "__main__":
    unittest.main()
