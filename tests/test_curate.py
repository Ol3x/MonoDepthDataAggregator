import gc
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
from zipfile import ZipFile

import numpy as np

from ds_utils import browse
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
            missing = self._archive(catalog, "release B", [], "missing", write_arrays=True)
            samples = sorted(
                browse.published_samples(catalog, "hypersim", report_error=self.fail),
                key=lambda sample: (sample.release, sample.source_id),
            )
            missing.unlink()
            projects = base / "projects"
            projects.mkdir()
            project = projects / "keep.json"
            root = tk.Tk()
            self.addCleanup(root.destroy)
            window = _CurationWindow(
                root, "hypersim", samples, project, {}, False, [catalog],
                lambda sample: browse.read_published_preview(sample, "hypersim"),
            )
            root.update()
            self.addCleanup(window.gallery_executor.shutdown)
            tree = window.tree
            dataset, = tree.get_children()
            first, second = tree.get_children(dataset)
            room, = tree.get_children(first)
            good, = tree.get_children(room)
            gone, corrupt = tree.get_children(second)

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

            self.assertEqual(tree.set(dataset, "included"), "0/3")
            window.default_toggle.invoke()
            self.assertEqual(tree.set(dataset, "included"), "3/3", window.notice.cget("text"))
            choose(first)
            click_include(first)
            self.assertEqual(tree.set(first, "included"), "0/1")
            self.assertEqual(tree.set(second, "included"), "2/2")
            choose(good)
            self.assertEqual(len(window.figure.axes), 5)
            click_include(good)
            self.assertEqual(tree.set(good, "included"), "Yes")
            click_include(good)
            self.assertEqual(tree.set(good, "included"), "No")

            choose(gone)
            wait_for(lambda: bool(window.preview_error.cget("text")))
            self.assertIn("No such file", window.preview_error.cget("text"))
            self.assertEqual(len(window.figure.axes), 5)
            choose(corrupt)
            wait_for(lambda: bool(window.preview_error.cget("text")))
            self.assertIn("rgb.npy", window.preview_error.cget("text"))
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

    def test_dataset_gallery_pages_across_releases(self):
        import tkinter as tk

        from ds_utils.curate import _CurationWindow

        with TemporaryDirectory() as directory:
            base = Path(directory)
            for i in range(7):
                self._archive(base, "A" if i < 4 else "B", ["scene"], str(i), write_arrays=True)
            samples = sorted(browse.published_samples(base, "hypersim", report_error=self.fail),
                             key=lambda sample: sample.source_id)
            root = tk.Tk()
            self.addCleanup(root.destroy)
            window = _CurationWindow(
                root, {"hypersim": samples}, base / "project.json", {}, False, [],
                lambda dataset, sample: browse.read_published_preview(sample, dataset),
            )
            self.addCleanup(window.gallery_executor.shutdown)
            root.update()
            self.assertEqual(list(window.gallery_axes), samples[:3])
            self.assertTrue(window.previous_page.instate(["disabled"]))
            window.next_page.invoke()
            self.assertEqual(list(window.gallery_axes), samples[3:6])
            window.next_page.invoke()
            self.assertEqual(list(window.gallery_axes), samples[6:])
            self.assertTrue(window.next_page.instate(["disabled"]))
            self.assertEqual(window.page_label.cget("text"), "7–7 of 7")
            window.previous_page.invoke()
            self.assertEqual(list(window.gallery_axes), samples[3:6])
            window.tree.selection_set(window.sample_rows[samples[-1]])
            root.update()
            self.assertFalse(window.page_controls.winfo_ismapped())
            self.assertEqual(list(window.gallery_axes), samples[6:])

    def _archive(self, catalog, release, hierarchy, source_id, *, write_arrays):
        name, metadata = _archive_metadata({
            "dataset": "hypersim", "release": release, "source_id": source_id,
            "source_path": "test.hdf5", "hierarchy": hierarchy,
            "adapter_version": "1", "preprocessing": {},
        })
        path = catalog / name
        with ZipFile(path, "w") as archive:
            archive.writestr("metadata.json", metadata)
            if write_arrays:
                arrays = {
                    "rgb": np.zeros((2, 2, 3), dtype=np.float32),
                    "range_m": np.full((2, 2), 7, dtype=np.float32),
                    "rays": np.tile(np.array([0, 0, -1], dtype=np.float32), (2, 2, 1)),
                    "geometry_valid": np.full((2, 2), True),
                }
                for field, array in arrays.items():
                    with archive.open(f"{field}.npy", "w") as member:
                        np.save(member, array, allow_pickle=False)
        return path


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
