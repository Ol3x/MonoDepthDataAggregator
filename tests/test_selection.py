from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ds_utils.selection import (
    Scope, is_selected, read_default_include, read_rules,
    update_default_include, update_rule,
)
from ds_utils.storage import StoragePreflightError


class SelectionTests(unittest.TestCase):
    def test_persistence_precedence_clear_and_project_isolation(self):
        with TemporaryDirectory() as directory:
            first = Path(directory) / "first.json"
            second = Path(directory) / "second.json"

            def edit(scope, selected):
                update_rule(first, scope, selected, protected_roots=())

            def selected(hierarchy=("scene", "cam"), release="r1", source="id", project=first):
                return is_selected(read_rules(project), "dataset", release, hierarchy, source)

            self.assertFalse(selected())
            edit(Scope("dataset"), True)
            edit(Scope("dataset", "r1", ("scene",)), True)
            edit(Scope("dataset", hierarchy=("scene", "cam")), False)
            self.assertFalse(selected())
            self.assertTrue(selected(("another",)))
            self.assertFalse(selected(project=second))
            edit(Scope("dataset", "r1", ("scene", "cam")), True)
            self.assertTrue(selected())
            self.assertFalse(selected(release="r2"))
            exact = Scope("dataset", "r1", source_id="id")
            edit(exact, False)
            self.assertFalse(selected())
            self.assertTrue(selected(source="another"))
            edit(exact, None)
            self.assertTrue(selected())

    def test_failure_leaves_previous_file_and_corrupt_state_is_preserved(self):
        with TemporaryDirectory() as directory:
            project = Path(directory) / "project.json"
            scope = Scope("dataset")
            update_rule(project, scope, True, protected_roots=())
            with patch("ds_utils.selection.os.replace", side_effect=OSError("rename failed")):
                with self.assertRaisesRegex(OSError, "rename failed"):
                    update_rule(project, scope, False, protected_roots=())
            self.assertEqual(read_rules(project), {scope: True})
            self.assertEqual(list(Path(directory).iterdir()), [project])
            project.write_text('{"version": 2, "rules": []}')
            with self.assertRaisesRegex(ValueError, "version 1"):
                update_rule(project, scope, False, protected_roots=())
            self.assertEqual(project.read_text(), '{"version": 2, "rules": []}')

    def test_rejects_protected_directory_and_symlinked_file(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            raw = root / "raw"
            raw.mkdir()
            project_dir = root / "projects"
            project_dir.mkdir()
            project = project_dir / "project.json"
            scope = Scope("dataset")
            with self.assertRaises(StoragePreflightError):
                update_rule(raw / project.name, scope, True, protected_roots=(raw,))
            self.assertEqual(list(raw.iterdir()), [])
            target = raw / "untouched"
            project.symlink_to(target)
            with self.assertRaises(OSError):
                update_rule(project, scope, True, protected_roots=(raw,))
            self.assertFalse(target.exists())

    def test_default_policy_persists_and_rules_override_it(self):
        with TemporaryDirectory() as directory:
            project = Path(directory) / "project.json"
            sample = Scope("dataset", "r1", source_id="sample")
            self.assertFalse(read_default_include(project))
            update_default_include(project, True, protected_roots=())
            self.assertTrue(is_selected(read_rules(project), "dataset", "r1", (), "sample", True))
            update_rule(project, sample, False, protected_roots=())
            self.assertFalse(is_selected(read_rules(project), "dataset", "r1", (), "sample", read_default_include(project)))
            update_default_include(project, False, protected_roots=())
            self.assertFalse(read_default_include(project))
            self.assertEqual(read_rules(project), {sample: False})

    def test_version_one_project_keeps_exclude_default(self):
        with TemporaryDirectory() as directory:
            project = Path(directory) / "project.json"
            project.write_text('{"version": 1, "rules": []}')
            self.assertFalse(read_default_include(project))
            update_default_include(project, True, protected_roots=())
            self.assertTrue(read_default_include(project))
            self.assertEqual(read_rules(project), {})
