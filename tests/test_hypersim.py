from contextlib import redirect_stderr, redirect_stdout
from importlib.util import find_spec
from io import StringIO
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

from ds_utils.hypersim import _standardize, main
from ds_utils.preview import read_preview_arrays
from ds_utils.sample_io import open_sample, read_metadata
from ds_utils.storage import _mount_for_fd, _open_directory, _read_mounts


class HypersimGeometryTest(unittest.TestCase):
    def setUp(self):
        # Camera-to-world rotates 90 degrees about world Z. Coordinates below
        # are specified in asset units and scene scale is 0.5 m per unit.
        self.orientation = np.array([[0, -1, 0], [1, 0, 0], [0, 0, 1]])
        self.center = np.array([10, 20, 30])
        self.world = np.array([[[14, 22, 26], [12, 16, 26], [8, 20, 30]]])
        self.depth = np.array([[3, 3, 1]], np.float32)
        self.entities = np.array([[1, 2, 3]])
        self.color = np.full((1, 3, 3), 0.5)

    def convert(self):
        return _standardize(
            self.color, self.world, self.depth, self.entities,
            self.orientation, self.center, 0.5,
        )[0]

    def test_pose_axes_and_range(self):
        sample = self.convert()
        np.testing.assert_array_equal(sample["geometry_valid"], [[True, True, True]])
        np.testing.assert_allclose(sample["rgb"], 0.8)
        np.testing.assert_allclose(sample["rays"][0, 2], [0, -1, 0])
        points = sample["rays"] * sample["range_m"][..., None]
        np.testing.assert_allclose(points[0, :2], [[1, 2, 2], [-2, 1, 2]])
        np.testing.assert_allclose(points[0, 2], [0, -1, 0])

    def test_rejects_inconsistent_published_range(self):
        self.depth[0, 0] = 6
        with self.assertRaisesRegex(ValueError, "Published range disagrees"):
            self.convert()

    def test_rejects_world_position_at_camera_center(self):
        self.world[0, 2] = self.center
        with self.assertRaisesRegex(ValueError, "cannot establish a ray"):
            self.convert()

    def test_rejects_inference_from_too_few_rendered_pixels(self):
        self.entities[0, 2] = -1
        with self.assertRaisesRegex(ValueError, "Not enough rendered pixels"):
            self.convert()

    def test_infers_projective_rays_for_unrendered_pixels(self):
        height, width = 6, 8
        row, col = np.indices((height, width))
        uv = np.stack((
            2 * (col + 0.5) / width - 1,
            1 - 2 * (row + 0.5) / height,
            np.ones((height, width)),
        ), axis=-1)
        matrix = np.array([[2, .2, .1], [.1, 1.5, -.05], [.02, -.03, 1]])
        rays = uv @ matrix.T
        rays /= np.linalg.norm(rays, axis=-1, keepdims=True)
        range_m = np.full((height, width), 2.5, dtype=np.float32)
        geometry_valid = np.ones((height, width), dtype=bool)
        geometry_valid[0, 0] = False
        geometry_valid[4, 5] = False
        range_m[~geometry_valid] = np.nan
        source_world = rays * range_m[..., None]
        source_world *= (1, -1, -1)
        entities = geometry_valid.astype(np.int32)
        entities[~geometry_valid] = -1
        color = np.full((height, width, 3), .5)

        sample, fit = _standardize(
            color, source_world, range_m, entities, np.eye(3), np.zeros(3), 1,
        )

        np.testing.assert_array_equal(sample["geometry_valid"], geometry_valid)
        np.testing.assert_allclose(sample["rays"], rays, atol=1e-6)
        self.assertEqual(fit["method"], "projective fit to camera-space directions from rendered world positions")
        self.assertGreater(fit["validation_pixels"], 0)
        self.assertLessEqual(fit["all_rendered_max_vector_error"], fit["acceptance_limit"])
        self.assertTrue(np.isnan(sample["range_m"][~geometry_valid]).all())

    def test_rejects_nonprojective_inferred_ray_map(self):
        height, width = 6, 8
        row, col = np.indices((height, width))
        uv = np.stack((
            2 * (col + 0.5) / width - 1,
            1 - 2 * (row + 0.5) / height,
            np.ones((height, width)),
        ), axis=-1)
        rays = uv + np.array([0, 0, 1])
        rays /= np.linalg.norm(rays, axis=-1, keepdims=True)
        range_m = np.full((height, width), 2.5, dtype=np.float32)
        rendered = np.ones((height, width), dtype=bool)
        rendered[0, 0] = False
        range_m[~rendered] = np.nan
        world = rays * range_m[..., None]
        world *= (1, -1, -1)
        world[1, 2, 0] += 1
        entities = rendered.astype(np.int32)
        entities[~rendered] = -1
        with self.assertRaisesRegex(ValueError, "disagrees with rendered directions"):
            _standardize(
                np.full((height, width, 3), .5), world, range_m, entities,
                np.eye(3), np.zeros(3), 1,
            )

    def test_calibration_fills_directions_without_filling_depth(self):
        # For a 1 × 3 grid the horizontal centers are -2/3, 0, 2/3.
        # This shifted matrix gives framework vectors (-1, 1, 2),
        # (1, 1, 2), (3, 1, 2), before normalization.
        matrix = np.array([[3, 0, 1], [0, 1, -1], [0, 0, -2]])
        sample, _ = _standardize(
            self.color, np.array([[[-1, 1, 2], [np.nan] * 3, [3, 1, 2]]]),
            np.array([[np.sqrt(6), 99, np.sqrt(14)]]), np.array([[1, -1, 2]]),
            np.diag([1, -1, -1]), np.zeros(3), 1, matrix,
        )
        np.testing.assert_array_equal(sample["geometry_valid"], [[True, False, True]])
        self.assertTrue(np.isnan(sample["range_m"][0, 1]))
        np.testing.assert_allclose(sample["rays"][0, 1], np.array([1, 1, 2]) / np.sqrt(6))

        matrix[0, 2] = 0
        with self.assertRaisesRegex(ValueError, "could not be verified"):
            _standardize(
                self.color, np.array([[[-1, 1, 2], [np.nan] * 3, [3, 1, 2]]]),
                np.array([[np.sqrt(6), 99, np.sqrt(14)]]), np.array([[1, -1, 2]]),
                np.diag([1, -1, -1]), np.zeros(3), 1, matrix,
            )


@unittest.skipUnless(sys.platform == "linux" and find_spec("h5py"), "requires Linux and h5py")
class HypersimBatchTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        root = Path(work.name).resolve()
        raw = root / "raw"
        self.std = root / "std"
        self.std.mkdir()
        self.config = SimpleNamespace(
            dataset_paths={"hypersim": {"raw": raw, "std": self.std, "std_viz": root / "std_viz"}}
        )
        self.scene = raw / "evermotion_dataset/scenes/ai_001_001"
        detail = self.scene / "_detail"
        trajectory = detail / "cam_00"
        self.centers = np.array([[2, 3, 4], [3, 4, 5], [5, 6, 7]])
        self.write_hdf5(trajectory / "camera_keyframe_frame_indices.hdf5", [0, 1, 2])
        self.write_hdf5(trajectory / "camera_keyframe_orientations.hdf5", [np.eye(3)] * 3)
        self.write_hdf5(trajectory / "camera_keyframe_positions.hdf5", self.centers)
        (detail / "metadata_scene.csv").write_text(
            "parameter_name,parameter_value\nmeters_per_asset_unit,0.5\n"
        )
        self.write_frame(0)
        self.write_frame(2)
        with _open_directory(self.std) as directory:
            mount = _mount_for_fd(directory, _read_mounts())
        self.publish = [
            "--expected-mount", str(mount.target), "--expected-source", mount.source,
            "--expected-mount-root", str(mount.root),
        ]

    def write_hdf5(self, path, values):
        import h5py

        path.parent.mkdir(parents=True, exist_ok=True)
        with h5py.File(path, "w") as h5:
            h5["dataset"] = values

    def write_frame(self, frame):
        stem = f"frame.{frame:04d}"
        images = self.scene / "images"
        final = images / "scene_cam_00_final_hdf5"
        geometry = images / "scene_cam_00_geometry_hdf5"
        offset = np.array([0, -6, -8 - 2 * frame])
        self.write_hdf5(final / f"{stem}.color.hdf5", [[[0.2, 0.3, 0.4]]])
        self.write_hdf5(geometry / f"{stem}.depth_meters.hdf5", [[np.linalg.norm(offset) / 2]])
        self.write_hdf5(geometry / f"{stem}.position.hdf5", [[self.centers[frame] + offset]])
        self.write_hdf5(geometry / f"{stem}.render_entity_id.hdf5", [[1]])

    def run_cli(self, *args, status=0):
        stdout, stderr = StringIO(), StringIO()
        argv = ["hypersim", "ai_001_001", "cam_00", *args]
        with (
            patch.dict(sys.modules, {"config": self.config}), patch.object(sys, "argv", argv),
            redirect_stdout(stdout), redirect_stderr(stderr),
        ):
            if status:
                with self.assertRaises(SystemExit) as error:
                    main()
                self.assertEqual(error.exception.code, status)
            else:
                main()
                self.assertEqual(stderr.getvalue(), "")
        return stdout.getvalue(), stderr.getvalue()

    def test_list_preserves_requested_order_and_check_only_publishes_nothing(self):
        stdout, _ = self.run_cli("2", "--check-only", "0")
        self.assertEqual(len(stdout.splitlines()), 2)
        self.assertLess(stdout.index("frame.0002"), stdout.index("frame.0000"))
        self.assertEqual(list(self.std.iterdir()), [])

    def test_malformed_batch_is_rejected_before_processing(self):
        for args, error in [
            (("0", "0"), "must be unique"),
            (("0", "10000"), "between 0 and 9999"),
            (("0", "2", "--preview"), "requires exactly one frame"),
        ]:
            with self.subTest(args=args):
                stdout, stderr = self.run_cli(*args, *self.publish, status=2)
                self.assertEqual(stdout, "")
                self.assertIn(error, stderr)
                self.assertEqual(list(self.std.iterdir()), [])

    def test_failed_frame_stops_batch_and_retry_reuses_earlier_archive(self):
        stdout, stderr = self.run_cli("2", "1", "0", *self.publish, status=1)
        self.assertIn("frame.0002", stdout)
        self.assertNotIn("frame.0000", stdout)
        self.assertIn("ai_001_001/cam_00/0001", stderr)
        self.assertIn("frame.0001.depth_meters.hdf5", stderr)
        (earlier,) = self.std.rglob("*.npz")
        before = earlier.stat()

        self.write_frame(1)
        self.run_cli("2", "1", "0", *self.publish)
        after = earlier.stat()
        self.assertEqual((before.st_ino, before.st_mtime_ns), (after.st_ino, after.st_mtime_ns))
        archives = sorted(self.std.rglob("*.npz"))
        self.assertEqual(len(archives), 3)
        frames = []
        for path in archives:
            with open_sample(path) as archive:
                metadata = read_metadata(archive)
            self.assertEqual(metadata["hierarchy"], ["ai_001_001", "cam_00"])
            self.assertEqual(metadata["source_path"], metadata["source_id"])
            frame = int(Path(metadata["source_id"]).name.split(".")[1])
            frames.append(frame)
            arrays = read_preview_arrays(path)
            points = arrays["range_m"][..., None] * arrays["rays"]
            np.testing.assert_allclose(points[0, 0], [0, 3, 4 + frame], atol=1e-6)
        self.assertCountEqual(frames, [0, 1, 2])
