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
        modules = {
            str(path.relative_to(ROOT)) for path in (ROOT / "ds_utils").glob("*.py")
            if path.name != "ds_utils.py"
        }
        inputs = {
            "LICENSE", "MANIFEST.in", "README.md", "mdda.py", "config.py", "config_local.example.py",
            "environment.yml", "pyproject.toml", "tools/check_diode_overlap.py", *modules,
            *(str(path.relative_to(ROOT)) for path in ROOT.glob("docs/**/*.md")),
            *(str(path.relative_to(ROOT)) for path in ROOT.glob("tests/test_*.py")),
        }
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
            self.assertEqual({name for name in contents if name.endswith(".py")}, modules)
            self.assertTrue(any(name.endswith("/licenses/LICENSE") for name in contents))

            installed = Path(workdir) / "installed"
            self.run_python(
                "-m", "pip", "install", "--no-index", "--no-deps", "--no-cache-dir",
                "--target", str(installed), str(archive), cwd=dist,
            )
            # Isolated mode removes the checkout and PYTHONPATH. Prefer the fresh
            # wheel over any older library installed in the build environment.
            self.run_python(
                "-c",
                "import importlib, pathlib, sys\n"
                "root = pathlib.Path(sys.argv[1])\n"
                "sys.path.insert(0, str(root))\n"
                "for name in sys.argv[2:]:\n"
                "    module = importlib.import_module(name)\n"
                "    assert pathlib.Path(module.__file__).is_relative_to(root), module.__file__",
                str(installed),
                *(name.removesuffix(".py").replace("/", ".") for name in sorted(modules)
                  if not name.endswith("__init__.py")),
                cwd=dist,
            )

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
