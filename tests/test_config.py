import runpy
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import ModuleType
from unittest.mock import patch


CONFIG = Path(__file__).resolve().parents[1] / "config.py"
NYU = "NYU-Depth-V2"
DIODE = "DIODE"


class ConfigTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.local = ModuleType("config_local")
        self.local.dataset_paths = {
            name: {role: str(self.root / role / name) for role in ("raw", "std", "std_viz")}
            for name in (NYU, DIODE)
        }

    def load_paths(self):
        with patch.dict(sys.modules, {"config_local": self.local}):
            return runpy.run_path(str(CONFIG))["dataset_paths"]

    def test_preserves_configured_paths_without_creating_directories(self):
        expected = {
            name: {role: Path(path) for role, path in entry.items()}
            for name, entry in self.local.dataset_paths.items()
        }
        self.assertEqual(self.load_paths(), expected)
        self.assertEqual(list(self.root.iterdir()), [])

    def test_rejects_relative_paths_for_every_role(self):
        entry = self.local.dataset_paths[NYU]
        for role in entry:
            with self.subTest(role=role), patch.dict(entry, {role: "relative"}):
                with self.assertRaisesRegex(ValueError, rf"{NYU}\.{role} must be an absolute path"):
                    self.load_paths()

    def test_rejects_raw_overlap_in_either_direction_for_every_output_role(self):
        raw = Path(self.local.dataset_paths[NYU]["raw"])
        for name in (NYU, DIODE):
            for role in ("std", "std_viz"):
                for output in (raw, raw / "derived", raw.parent):
                    entry = self.local.dataset_paths[name]
                    with self.subTest(name=name, role=role, output=output), patch.dict(entry, {role: output}):
                        message = rf"{name}\.{role} overlaps {NYU}\.raw"
                        with self.assertRaisesRegex(ValueError, message):
                            self.load_paths()

    def test_rejects_overlap_through_a_symlink_to_another_raw_root(self):
        raw = Path(self.local.dataset_paths[NYU]["raw"])
        raw.mkdir(parents=True)
        alias = self.root / "alias"
        alias.symlink_to(raw, target_is_directory=True)
        self.local.dataset_paths[DIODE]["std"] = alias / "missing-output"
        with self.assertRaisesRegex(ValueError, rf"{DIODE}\.std overlaps {NYU}\.raw"):
            self.load_paths()
        self.assertEqual(list(raw.iterdir()), [])

    def test_rejects_overlapping_output_roles_within_a_dataset(self):
        self.local.dataset_paths[NYU]["std_viz"] = self.root / "std" / NYU / "viz"
        with self.assertRaisesRegex(ValueError, rf"{NYU}\.std overlaps {NYU}\.std_viz"):
            self.load_paths()

    def test_rejects_symlink_loops_and_non_directory_ancestors(self):
        loop = self.root / "loop"
        loop.symlink_to(loop, target_is_directory=True)
        file = self.root / "file"
        file.touch()
        entry = self.local.dataset_paths[NYU]
        for parent in (loop, file):
            with self.subTest(parent=parent), patch.dict(entry, {"std": parent / "output"}):
                with self.assertRaisesRegex(ValueError, rf"Cannot resolve {NYU}\.std"):
                    self.load_paths()

    def test_accepts_similar_prefixes_that_are_separate_paths(self):
        entry = self.local.dataset_paths[NYU]
        entry["std"] = f"{entry['raw']}-derived"
        self.assertEqual(self.load_paths()[NYU]["std"], Path(entry["std"]))

    def test_rejects_missing_roles_and_unknown_dataset_names(self):
        entry = self.local.dataset_paths[NYU]
        del entry["std_viz"]
        with self.assertRaisesRegex(ValueError, f"{NYU} must configure raw, std and std_viz"):
            self.load_paths()
        self.local.dataset_paths = {"unknown": entry}
        with self.assertRaisesRegex(ValueError, "Unknown dataset: unknown"):
            self.load_paths()

    def test_loads_when_no_local_configuration_is_installed(self):
        with patch.dict(sys.modules, {"config_local": None}):
            self.assertEqual(runpy.run_path(str(CONFIG))["dataset_paths"], {})
