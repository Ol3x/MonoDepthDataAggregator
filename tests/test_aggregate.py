import unittest
from unittest.mock import patch

import numpy as np

from ds_utils.aggregate import iter_project_samples


class AggregationTests(unittest.TestCase):
    def setUp(self):
        self.recipe = dict(version=1, manifest={}, crop=[1, 0, 2, 1], min_valid_fraction=0.5)
        self.valid = np.array([[True, False, True], [True, True, True]])
        self.arrays = {
            "geometry_valid": self.valid,
            "range_m": np.where(self.valid, 7, np.nan).astype("float32"),
            "rays": np.array([[[1, 0, 0], [0, 0, -1], [0, -1, 0]]] * 2, dtype="float32"),
            "rgb": np.arange(18, dtype="float32").reshape(2, 3, 3) / 18,
            "source_observed": self.valid,
            "depth_filled": np.zeros_like(self.valid),
        }

    def run_recipe(self, **options):
        with patch("ds_utils.aggregate.iter_samples", return_value=[({"source_id": "s"}, self.arrays)]):
            return list(iter_project_samples(self.recipe, {}, **options))

    def test_aligned_crop_and_inclusive_threshold(self):
        (_, arrays), = self.run_recipe()
        for field, values in self.arrays.items():
            np.testing.assert_equal(arrays[field], values[0:1, 1:3])
        self.recipe["min_valid_fraction"] = 0.51
        omitted = []
        self.assertEqual(self.run_recipe(on_excluded=lambda m, f: omitted.append((m["source_id"], f))), [])
        self.assertEqual(omitted, [("s", 0.5)])
        self.recipe["crop"] = None
        self.assertEqual(len(self.run_recipe()), 1)

    def test_invalid_configuration_and_out_of_bounds(self):
        for crop in ([1, 1, 3, 2], [True, 0, 2, 1], [-1, 0, 2, 1]):
            with self.subTest(crop=crop), self.assertRaisesRegex(ValueError, "crop"):
                self.recipe["crop"] = crop
                self.run_recipe()
        self.recipe["crop"] = None
        for minimum in (float("nan"), True, 1.001):
            self.recipe["min_valid_fraction"] = minimum
            with self.assertRaisesRegex(ValueError, "min_valid_fraction"):
                self.run_recipe()
