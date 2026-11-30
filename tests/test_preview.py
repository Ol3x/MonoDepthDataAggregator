import unittest
from unittest.mock import patch

import numpy as np
from matplotlib.backend_bases import KeyEvent, MouseEvent
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from ds_utils.preview import sample_figure


class PreviewTests(unittest.TestCase):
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
