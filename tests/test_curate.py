import gc
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import time
import unittest
from unittest.mock import patch
import numpy as np

from ds_utils import browse
from ds_utils.curation_catalog import CurationCatalog, register_published_sample
from ds_utils.sharding import open_sample_catalog
from ds_utils.writer import _archive_metadata


@unittest.skipUnless(os.environ.get("MDDA_TEST_DESKTOP") == "1", "requires an interactive Tk display")
class DesktopCurationTests(unittest.TestCase):
    def setUp(self):
        # Collect destroyed Tk figures on the UI thread before starting workers.
        gc.collect()

    def test_scope_edits_and_preview_error_recovery(self):
        import tkinter as tk

        from ds_utils.curate import _CurationWindow

        with TemporaryDirectory() as directory:
            base = Path(directory)
            catalog = base / "std"
            catalog.mkdir()
            self._archive(catalog, "release A", ["room"], "view", write_arrays=True)
            self._archive(catalog, "release B", [], "view", write_arrays=False)
            projects = base / "projects"
            projects.mkdir()
            project = projects / "keep.json"
            root = tk.Tk()
            self.addCleanup(root.destroy)
            curation_catalog = CurationCatalog(catalog, "hypersim")
            window = _CurationWindow(
                root, {"hypersim": curation_catalog}, project, {}, False, [catalog],
                self._open_preview,
            )
            root.update()
            self.addCleanup(window.close)
            tree = window.tree
            dataset, = tree.get_children()
            first, second = tree.get_children(dataset)
            tree.item(first, open=True)
            window._load_children(first)
            root.update()
            room, = tree.get_children(first)
            tree.item(room, open=True)
            window._load_children(room)
            tree.item(second, open=True)
            window._load_children(second)
            root.update()
            good, = tree.get_children(room)
            corrupt, = tree.get_children(second)

            def choose(row):
                tree.see(row)
                tree.selection_set(row)
                root.update()

            def click_include(row):
                x, y, width, height = tree.bbox(row, "#1")
                tree.event_generate("<Button-1>", x=x + width // 2, y=y + height // 2)
                root.update()

            def wait_for(predicate):
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline and not predicate():
                    root.update()
                    time.sleep(0.01)
                root.update()

            self.assertEqual(tree.set(dataset, "included"), "0/2")
            window.default_toggle.invoke()
            self.assertEqual(tree.set(dataset, "included"), "2/2", window.notice.cget("text"))
            choose(first)
            click_include(first)
            self.assertEqual(tree.set(first, "included"), "0/1")
            self.assertEqual(tree.set(second, "included"), "1/1")
            choose(good)
            self.assertEqual(len(window.figure.axes), 5)
            click_include(good)
            self.assertEqual(tree.set(good, "included"), "Yes")
            click_include(good)
            self.assertEqual(tree.set(good, "included"), "No")

            choose(corrupt)
            wait_for(lambda: bool(window.preview_error.cget("text")))
            self.assertIn("missing", window.preview_error.cget("text"))
            click_include(corrupt)
            self.assertEqual(tree.set(corrupt, "included"), "No")
            self.assertTrue(window.preview_error.winfo_ismapped())
            choose(good)
            self.assertFalse(window.preview_error.winfo_ismapped())
            self.assertEqual(len(window.figure.axes), 5)

            project.write_bytes(b"broken project")
            click_include(good)
            self.assertIn("Could not save project", window.notice.cget("text"))
            self.assertEqual(project.read_bytes(), b"broken project")
            self.assertEqual(tree.set(good, "included"), "No")

    def test_release_gallery_pages_and_sample_navigation(self):
        import tkinter as tk

        from ds_utils.curate import _CurationWindow

        with TemporaryDirectory() as directory:
            base = Path(directory)
            for i in range(7):
                self._archive(base, "A" if i < 4 else "B", [], str(i), write_arrays=True)
            root = tk.Tk()
            self.addCleanup(root.destroy)
            catalog = CurationCatalog(base, "hypersim")
            window = _CurationWindow(
                root, {"hypersim": catalog}, base / "project.json", {}, False, [],
                self._open_preview,
            )
            self.addCleanup(window.close)
            root.update()
            dataset, = window.tree.get_children()
            release_a, _release_b = window.tree.get_children(dataset)
            window.tree.selection_set(release_a)
            window.tree.item(release_a, open=True)
            window._load_children(release_a)
            root.update()
            first_page, more, cursor = catalog.samples("A", limit=3)
            self.assertTrue(more)
            self.assertEqual(list(window.gallery_axes), first_page)
            self.assertTrue(window.previous_page.instate(["disabled"]))
            window.next_page.invoke()
            second_page, more, _ = catalog.samples("A", after=cursor, limit=3)
            self.assertFalse(more)
            self.assertEqual(list(window.gallery_axes), second_page)
            self.assertTrue(window.next_page.instate(["disabled"]))
            self.assertEqual(window.page_label.cget("text"), "Page 2")
            window.previous_page.invoke()
            self.assertEqual(list(window.gallery_axes), first_page)
            sample = next(sample for sample in catalog.samples("A", limit=1)[0])
            window.tree.selection_set(window.sample_rows[sample])
            root.update()
            self.assertFalse(window.page_controls.winfo_ismapped())
            self.assertEqual(list(window.gallery_axes), [sample])

    def test_running_gui_sees_publication_and_wipe_without_backfill(self):
        import tkinter as tk

        from ds_utils.curate import _CurationWindow

        with TemporaryDirectory() as directory:
            base = Path(directory)
            catalog_root = base / "std"
            catalog_root.mkdir()
            self._archive(catalog_root, "release A", ["room"], "camera1", write_arrays=True)
            project = base / "project.json"
            root = tk.Tk()
            self.addCleanup(root.destroy)
            catalog = CurationCatalog(catalog_root, "hypersim")
            window = _CurationWindow(
                root, {"hypersim": catalog}, project, {}, False, [catalog_root],
                self._open_preview,
            )
            self.addCleanup(window.close)
            root.update()
            dataset, = window.tree.get_children()
            release, = window.tree.get_children(dataset)
            window.tree.item(release, open=True)
            window._load_children(release)
            root.update()
            room, = window.tree.get_children(release)
            window.tree.item(room, open=True)
            window._load_children(room)
            root.update()

            def wait_for(predicate):
                deadline = time.monotonic() + 3
                while time.monotonic() < deadline and not predicate():
                    root.update()
                    time.sleep(0.01)
                root.update()

            self._archive(catalog_root, "release A", ["room"], "camera2", write_arrays=True)
            wait_for(lambda: tree_has_source(window, "camera2"))
            self.assertTrue(tree_has_source(window, "camera2"))
            self.assertEqual(catalog.sample_count("release A", ("room",), descendants=False), 2)

            from wipe import wipe_dataset

            viz = base / "viz"
            viz.mkdir()
            raw = base / "raw"
            raw.mkdir()
            mount = SimpleNamespace(target=Path("/mnt"), source="test-volume", root=Path("/"))
            with patch("wipe._mount_identity", return_value=mount), patch("wipe.preflight_output"):
                wipe_dataset(
                    {"std": catalog_root, "std_viz": viz},
                    {"hypersim": {"raw": raw}},
                )
            wait_for(lambda: not window.tree.get_children(dataset))
            self.assertFalse(catalog.available())
            self.assertEqual(catalog.total_count(), 0)
            self.assertFalse(any(catalog_root.glob("**/*.npz")))

    def _archive(self, catalog, release, hierarchy, source_id, *, write_arrays):
        details = {
            "dataset": "hypersim", "release": release, "source_id": source_id,
            "source_path": "test.hdf5", "hierarchy": hierarchy,
            "adapter_version": "1", "preprocessing": {},
        }
        name, metadata = _archive_metadata(details)
        path = catalog / "00" / "00" / "00" / "00" / name
        path.parent.mkdir(parents=True, exist_ok=True)
        arrays = {}
        if write_arrays:
            arrays = {
                "rgb": np.zeros((2, 2, 3), dtype=np.float32),
                "range_m": np.full((2, 2), 7, dtype=np.float32),
                "rays": np.tile(np.array([0, 0, -1], dtype=np.float32), (2, 2, 1)),
                "geometry_valid": np.full((2, 2), True),
            }
        np.savez(path, metadata=np.asarray(metadata.decode("ascii")), **arrays)
        relative = path.relative_to(catalog).as_posix()
        with open_sample_catalog(catalog, recover=False) as connection:
            ordinal = connection.execute("SELECT COALESCE(MAX(ordinal),-1)+1 FROM samples").fetchone()[0]
            connection.execute(
                "INSERT INTO samples(sample_name,relative_path,ordinal) VALUES (?,?,?)",
                (name, relative, ordinal),
            )
        register_published_sample(catalog, name, relative, details)
        return path

    @staticmethod
    def _open_preview(dataset, sample):
        published = browse.PublishedSample(
            sample.release, sample.hierarchy, sample.source_id, sample.path
        )
        return browse.read_published_preview(published, dataset)


def tree_has_source(window, source_id):
    return any(sample.source_id == source_id for sample in window.samples.values())


class CurationArgumentsTests(unittest.TestCase):
    def test_gui_requires_project_and_allows_omitted_dataset(self):
        for options in ([], ["hypersim", "--project", "x"], ["--release", "one", "--project", "x"]):
            with self.subTest(options=options), patch("sys.argv", ["browse", *options, "--gui"]):
                with patch("sys.stderr") as errors, self.assertRaises(SystemExit) as caught:
                    browse.main()
                self.assertEqual(caught.exception.code, 2)
                self.assertIn("--gui requires --project", "".join(call.args[0] for call in errors.write.call_args_list))

    def test_dataset_required_outside_gui(self):
        with patch("sys.argv", ["browse"]):
            with patch("sys.stderr") as errors, self.assertRaises(SystemExit) as caught:
                browse.main()
            self.assertEqual(caught.exception.code, 2)
            self.assertIn("a dataset is required", "".join(call.args[0] for call in errors.write.call_args_list))
