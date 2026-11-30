"""Check the source and wheel distributions using the Mamba build dependencies."""

from importlib.util import find_spec
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
import unittest
import zipfile


ROOT = Path(__file__).resolve().parents[1]
BUILD_TOOLS = ("pip", "setuptools", "wheel")


@unittest.skipUnless(
    all(find_spec(tool) is not None for tool in BUILD_TOOLS),
    "requires the build tools in environment.yml",
)
class PackagingTests(unittest.TestCase):
    def test_source_archive_can_build_core_wheel_without_local_config(self):
        inputs = (
            "LICENSE",
            "MANIFEST.in",
            "README.md",
            "config.py",
            "config_local.example.py",
            "docs/sample-contract-v1.md",
            "docs/datasets/nyu-depth-v2.md",
            "docs/datasets/hypersim.md",
            "ds_utils/__init__.py",
            "ds_utils/geometry.py",
            "ds_utils/sample.py",
            "ds_utils/storage.py",
            "ds_utils/writer.py",
            "ds_utils/hypersim.py",
            "ds_utils/ibims.py",
            "ds_utils/ibims_planes.py",
            "ds_utils/preview.py",
            "ds_utils/browse.py",
            "ds_utils/curate.py",
            "ds_utils/selection.py",
            "ds_utils/manifest.py",
            "ds_utils/aggregate.py",
            "environment.yml",
            "pyproject.toml",
            "tests/test_config.py",
            "tests/test_geometry.py",
            "tests/test_packaging.py",
            "tests/test_sample.py",
            "tests/test_storage.py",
            "tests/test_writer.py",
        )
        with TemporaryDirectory() as workdir:
            source = Path(workdir) / "source"
            dist = Path(workdir) / "dist"
            for name in inputs:
                target = source / name
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(ROOT / name, target)
            (source / "config_local.py").write_text("raise RuntimeError('local config fixture')\n")
            (source / "ds_utils/ds_utils.py").write_text("raise RuntimeError('legacy helper fixture')\n")

            self.run_python(
                "-c",
                "import sys; from setuptools.build_meta import build_sdist; build_sdist(sys.argv[1])",
                str(dist),
                cwd=source,
            )
            (archive,) = dist.glob("*.tar.gz")
            with tarfile.open(archive, "r:gz") as sdist:
                sources = {"/".join(PurePosixPath(name).parts[1:]) for name in sdist.getnames()}
            self.assertTrue(set(inputs) <= sources, set(inputs) - sources)
            self.assertNotIn("config_local.py", sources)
            self.assertNotIn("ds_utils/ds_utils.py", sources)

            self.run_python(
                "-m", "pip", "wheel", "--no-index", "--no-build-isolation",
                "--no-deps", "--no-cache-dir", "--wheel-dir", str(dist), str(archive),
                cwd=dist,
            )
            (archive,) = dist.glob("*.whl")
            with zipfile.ZipFile(archive) as wheel:
                contents = set(wheel.namelist())
            modules = {name for name in contents if name.endswith(".py")}
            self.assertEqual(
                modules,
                {
                    "ds_utils/__init__.py",
                    "ds_utils/geometry.py",
                    "ds_utils/sample.py",
                    "ds_utils/storage.py",
                    "ds_utils/writer.py",
                    "ds_utils/hypersim.py",
                    "ds_utils/ibims.py",
                    "ds_utils/ibims_planes.py",
                    "ds_utils/preview.py",
                    "ds_utils/browse.py",
                    "ds_utils/curate.py",
                    "ds_utils/selection.py",
                    "ds_utils/manifest.py",
                    "ds_utils/aggregate.py",
                },
            )
            self.assertTrue(any(name.endswith("/licenses/LICENSE") for name in contents))

    def run_python(self, *args, cwd):
        process = subprocess.run(
            [sys.executable, "-I", *args],
            cwd=cwd,
            env={**os.environ, "PIP_CONFIG_FILE": os.devnull},
            capture_output=True,
            text=True,
            timeout=60,
        )
        self.assertEqual(process.returncode, 0, process.stdout + process.stderr)
