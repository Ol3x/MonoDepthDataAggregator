import unittest
from unittest.mock import patch

import numpy as np
from matplotlib.backend_bases import KeyEvent, MouseEvent
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure
from mpl_toolkits.mplot3d.proj3d import proj_transform

from ds_utils.preview import draw_sample, sample_figure


class PreviewTests(unittest.TestCase):
    def test_cloud_contains_one_point_per_valid_pixel_above_old_limit(self):
        shape = (101, 200)
        valid = np.ones(shape, dtype=bool)
        valid[21, 45] = False
        distances = np.arange(1, valid.size + 1, dtype=np.float32).reshape(shape)
        distances[~valid] = np.nan
        rays = np.zeros((*shape, 3), dtype=np.float32)
        rays[..., 2] = -1
        figure = Figure()
        draw_sample(
            figure, rgb=np.zeros((*shape, 3), dtype=np.float32),
            range_m=distances, rays=rays, geometry_valid=valid, stacked=True,
        )
        cloud = figure.axes[2]
        x, y, z = cloud.collections[0]._offsets3d
        self.assertEqual(len(z), 20199)
        np.testing.assert_array_equal(x, 0)
        np.testing.assert_array_equal(y, 0)
        np.testing.assert_array_equal(z, -distances[valid])

    def test_cloud_opens_with_camera_axes_aligned_to_screen(self):
        for stacked in (False, True):
            with self.subTest(stacked=stacked):
                figure = Figure()
                draw_sample(
                    figure,
                    rgb=np.zeros((1, 1, 3), dtype=np.float32),
                    range_m=np.ones((1, 1), dtype=np.float32),
                    rays=np.array([[[0, 0, 1]]], dtype=np.float32),
                    geometry_valid=np.ones((1, 1), dtype=bool),
                    stacked=stacked,
                )
                cloud = figure.axes[2]
                center = np.array([np.mean(limits) for limits in
                                   (cloud.get_xlim(), cloud.get_ylim(), cloud.get_zlim())])
                points = np.vstack([center, center + 0.01 * np.eye(3)])
                x, y, z = proj_transform(*points.T, cloud.get_proj())
                self.assertGreater(x[1], x[0])
                self.assertLess(y[2], y[0])
                self.assertGreater(z[3], z[0])
                np.testing.assert_allclose(x[2:], x[0], atol=1e-12)
                np.testing.assert_allclose(y[[1, 3]], y[0], atol=1e-12)

    def test_pixel_probe_links_images_and_signed_camera_space(self):
        figure = Figure(figsize=(13, 5), layout="constrained")
        canvas = FigureCanvasAgg(figure)
        with patch("matplotlib.pyplot.figure", return_value=figure):
            sample_figure(
                rgb=np.zeros((1, 2, 3), dtype=np.float32),
                range_m=np.array([[5, np.nan]], dtype=np.float32),
                rays=np.array([[[0, 0.6, -0.8], [1, 0, 0]]], dtype=np.float32),
                geometry_valid=np.array([[True, False]]),
            )
        image, depth, cloud = figure.axes[:3]
        canvas.draw()

        def click(axis, col):
            x, y = axis.transData.transform((col, 0))
            event = MouseEvent("button_press_event", canvas, x, y, button=1)
            canvas.callbacks.process(event.name, event)

        click(depth, 0)
        for axis in (image, depth):
            self.assertEqual(axis.lines[0].get_data(), ([0], [0]))
        np.testing.assert_allclose(cloud.lines[0].get_data_3d(), [[0], [3], [-4]])
        self.assertIn("Range 5.000 m", figure.texts[0].get_text())

        click(image, 1)
        self.assertIn("Pixel (1, 0)   Missing range", figure.texts[0].get_text())
        self.assertEqual(cloud.lines[0].get_data_3d(), ([], [], []))

        event = KeyEvent("key_press_event", canvas, key="escape")
        canvas.callbacks.process(event.name, event)
        for axis in (image, depth):
            self.assertEqual(axis.lines[0].get_data(), ([], []))
