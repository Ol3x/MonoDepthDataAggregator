from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import unittest

import numpy as np

from ds_utils.curation_catalog import (
    CurationCatalog,
    backfill_catalog,
    register_published_sample,
)
from ds_utils.selection import Scope
from ds_utils.sharding import open_sample_catalog
from ds_utils.writer import _archive_metadata


class CurationCatalogTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "std"
        self.root.mkdir()
        self.index = Path(temporary.name) / "project" / "catalog.sqlite3"

    def _metadata(self, release, hierarchy, source_id):
        return {
            "dataset": "fixture",
            "release": release,
            "source_id": source_id,
            "source_path": f"{release}/{source_id}.png",
            "adapter_version": "test",
            "hierarchy": list(hierarchy),
            "preprocessing": {},
        }

    def _archive(self, ordinal, release, hierarchy, source_id):
        metadata = self._metadata(release, hierarchy, source_id)
        sample_name, encoded = _archive_metadata(metadata)
        relative = Path("00/00/00/00") / sample_name
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as stream:
            np.savez(stream, metadata=np.asarray(encoded.decode("ascii")))
        with open_sample_catalog(self.root, recover=False) as connection:
            connection.execute(
                "INSERT INTO samples(sample_name,relative_path,ordinal) VALUES (?,?,?)",
                (sample_name, relative.as_posix(), ordinal),
            )
        return sample_name

    def test_background_backfill_builds_pages_and_sparse_selection_counts(self):
        for sample in (
            self._archive(0, "A", ("room1", "cam1"), "room1/cam1"),
            self._archive(1, "A", ("room1", "cam2"), "room1/cam2"),
            self._archive(2, "A", ("room2", "cam1"), "room2/cam1"),
            self._archive(3, "B", (), "root"),
        ):
            self.assertTrue(sample.endswith(".npz"))
        progress = []
        backfill_catalog(self.root, "fixture", self.index, progress.append, Event(), batch_size=2)

        self.assertTrue(progress[-1].complete)
        self.assertEqual((progress[-1].indexed, progress[-1].errors), (4, 0))
        catalog = CurationCatalog(self.root, "fixture", self.index)
        releases, more = catalog.releases(limit=1)
        self.assertEqual(releases, [("A", 3, 0)])
        self.assertTrue(more)
        branches, more = catalog.children("A")
        self.assertFalse(more)
        self.assertEqual([branch[0] for branch in branches], ["room1", "room2"])

        first, more, cursor = catalog.samples("A", ("room1",), limit=1)
        self.assertTrue(more)
        second, more, _ = catalog.samples("A", ("room1",), after=cursor, limit=1)
        self.assertFalse(more)
        self.assertEqual([first[0].source_id, second[0].source_id], ["room1/cam1", "room1/cam2"])

        rules = {
            Scope("fixture", "A"): True,
            Scope("fixture", "A", ("room1",)): False,
            Scope("fixture", "A", ("room1", "cam2")): True,
            Scope("fixture", "A", source_id="room2/cam1"): True,
        }
        self.assertEqual(catalog.included_count(rules, False, "A"), 2)
        self.assertEqual(catalog.included_count(rules, False), 2)
        self.assertEqual(catalog.total_count(), 4)
        with open_sample_catalog(self.root, recover=False, readonly=True) as source:
            self.assertIsNone(source.execute(
                "SELECT value FROM curation_state WHERE key='complete'"
            ).fetchone())

    def test_publication_index_is_incremental_and_idempotent(self):
        metadata = self._metadata("A", ("scene", "camera"), "scene/camera")
        sample_name, _ = _archive_metadata(metadata)
        relative = f"00/00/00/00/{sample_name}"
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        _, encoded = _archive_metadata(metadata)
        with path.open("wb") as stream:
            np.savez(stream, metadata=np.asarray(encoded.decode("ascii")))
        with open_sample_catalog(self.root, recover=False) as connection:
            connection.execute(
                "INSERT INTO samples(sample_name,relative_path,ordinal) VALUES (?,?,?)",
                (sample_name, relative, 0),
            )

        register_published_sample(self.root, sample_name, relative, metadata)
        register_published_sample(self.root, sample_name, relative, metadata)
        with open_sample_catalog(self.root, recover=False) as connection:
            connection.execute(
                "INSERT INTO curation_state(key,value) VALUES ('complete','1')"
            )
        self.assertFalse(CurationCatalog(self.root, "fixture", self.index).source_ready)
        backfill_catalog(self.root, "fixture", self.index, lambda _progress: None, Event())
        catalog = CurationCatalog(self.root, "fixture", self.index)
        self.assertTrue(catalog.source_ready)
        self.assertEqual(catalog.sample_count("A"), 1)
        samples, more, _ = catalog.samples("A", ("scene",), limit=1)
        self.assertFalse(more)
        self.assertEqual(samples[0].source_id, "scene/camera")
        samples[0].path.unlink()
        self.assertEqual(catalog.samples("A", ("scene",))[0], [])
        with open_sample_catalog(self.root, recover=False, readonly=True) as connection:
            self.assertEqual(connection.execute(
                "SELECT value FROM curation_state WHERE key='indexed_count'"
            ).fetchone()[0], "1")


if __name__ == "__main__":
    unittest.main()
