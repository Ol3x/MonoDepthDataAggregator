from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from ds_utils.curation_catalog import (
    CurationCatalog,
    register_published_sample,
)
from ds_utils.selection import Scope
from ds_utils.sharding import (
    open_sample_catalog,
    read_dataset_kpi,
)
from ds_utils.writer import _archive_metadata


class CurationCatalogTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name) / "std"
        self.root.mkdir()
        self.sources = []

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

    def _archive(self, release, hierarchy, source_id, *, support_status="unverified"):
        metadata = self._metadata(release, hierarchy, source_id)
        sample_name, encoded = _archive_metadata(metadata)
        ordinal = len(self.sources)
        relative = Path(f"{ordinal // 64:02d}/00/00/00") / sample_name
        path = self.root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("wb") as stream:
            np.savez(stream, metadata=np.asarray(encoded.decode("ascii")))
        with open_sample_catalog(self.root, recover=False) as connection:
            connection.execute(
                "INSERT INTO samples(sample_name,relative_path,ordinal) VALUES (?,?,?)",
                (sample_name, relative.as_posix(), ordinal),
            )
        self.sources.append((release, source_id))
        register_published_sample(
            self.root, sample_name, relative.as_posix(), metadata,
            support_status=support_status,
        )
        return sample_name

    def _set_source_total(self):
        with open_sample_catalog(self.root, recover=False) as connection:
            connection.execute(
                "INSERT INTO dataset_state(dataset,source_total,generation,complete,implementation) "
                "VALUES ('fixture',?,1,1,'fixture-fingerprint') "
                "ON CONFLICT(dataset) DO UPDATE SET source_total=excluded.source_total",
                (len(self.sources),),
            )

    def test_paged_hierarchy_and_sparse_selection_use_authoritative_catalog(self):
        self._archive("A", ("room1", "cam1"), "room1/cam1", support_status="supported")
        self._archive("A", ("room1", "cam2"), "room1/cam2")
        self._archive("A", ("room2", "cam1"), "room2/cam1")
        self._archive("B", (), "root")
        self._set_source_total()

        catalog = CurationCatalog(self.root, "fixture")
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
        self.assertEqual(read_dataset_kpi(self.root, "fixture")["supported"], 1)
        catalog.close()

    def test_live_reader_sees_published_sample_and_kpi_in_same_catalog(self):
        self._archive("A", ("scene", "camera1"), "scene/camera1", support_status="supported")
        self._set_source_total()
        catalog = CurationCatalog(self.root, "fixture")
        catalog.changed()  # consume the initial connection event
        self.assertEqual(catalog.sample_count("A"), 1)

        self._archive("A", ("scene", "camera2"), "scene/camera2", support_status="supported")
        self._set_source_total()
        self.assertTrue(catalog.changed())
        self.assertEqual(catalog.sample_count("A"), 2)
        samples, more, _ = catalog.samples("A", ("scene",), limit=10)
        self.assertFalse(more)
        self.assertEqual([sample.source_id for sample in samples], ["scene/camera1", "scene/camera2"])
        kpi = read_dataset_kpi(self.root, "fixture")
        self.assertEqual((kpi["supported"], kpi["processed"], kpi["remaining"]), (2, 2, 0))
        catalog.close()

    def test_wipe_hides_samples_and_clears_supported_count_immediately(self):
        self._archive("A", ("scene",), "scene/camera", support_status="supported")
        self._set_source_total()
        catalog = CurationCatalog(self.root, "fixture")
        catalog.changed()
        self.assertEqual(catalog.total_count(), 1)

        from wipe import wipe_dataset

        base = self.root.parent
        viz = base / "viz"
        viz.mkdir()
        raw = base / "raw"
        raw.mkdir()
        mount = SimpleNamespace(target=Path("/mnt"), source="test-volume", root=Path("/"))
        with patch("wipe._mount_identity", return_value=mount), patch("wipe.preflight_output"):
            wipe_dataset(
                {"std": self.root, "std_viz": viz},
                {"fixture": {"raw": raw}},
            )
        self.assertTrue(catalog.changed())
        self.assertFalse(catalog.available())
        self.assertEqual(catalog.total_count(), 0)
        self.assertFalse(any(self.root.glob("**/*.npz")))
        kpi = read_dataset_kpi(self.root, "fixture")
        self.assertEqual((kpi["supported"], kpi["processed"], kpi["remaining"]), (0, 0, 1))
        catalog.close()


if __name__ == "__main__":
    unittest.main()
