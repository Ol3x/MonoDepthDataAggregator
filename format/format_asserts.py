# format_asserts.py
import numpy as np
from numpy.typing import NDArray

def format_asserts(
    img: NDArray[np.float32],
    e_depth: NDArray[np.float32],
    rays: NDArray[np.float32],
    valid: NDArray[np.bool_],
):

    assert img.ndim == 3 and img.shape[-1] == 3, f"wrong img shape: {img.shape}"
    assert e_depth.ndim == 2,                      f"wrong e_depth shape: {e_depth.shape}"
    assert rays.ndim == 3 and rays.shape[-1] == 3, f"wrong rays shape: {rays.shape}"
    assert valid.ndim == 2,                 f"wrong e_depth mask shape: {valid.shape}"

    H, W, _ = img.shape
    assert e_depth.shape == (H, W), f"e_depth shape {e_depth.shape} does not match img {(H, W)}"
    assert rays.shape == (H, W, 3), f"rays shape {rays.shape} does not match img {(H, W, 3)}"
    assert valid.shape == (H, W),   f"valid shape {valid.shape} does not match img {(H, W)}"

    assert np.isfinite(img).all(), "img contains non-finite data after standardization"
    assert np.isfinite(rays).all(), "rays contains non-finite data after standardization"
    assert np.isfinite(e_depth[valid]).all(), "e_depth contains non finite data for valid mask values"

    assert ((0.0 <= img) & (img <= 1.0)).all(), "img contains data outside [0,1]"

    assert valid.any(), "sample is completely invalid (no valid pixels)"

    assert valid.mean() >= 0.30, (
        f"sample has only {valid.mean():.1%} valid pixels (minimum: 30%)"
    )

    assert (e_depth[valid] != 0).all(), "e_depth contains zero-valued data for valid mask values"
    assert (e_depth[valid] >= 0).all(), "e_depth contains negative data for valid mask values"

    ray_norm = np.linalg.norm(rays, axis=-1)
    assert np.all(np.abs(ray_norm - 1.0) < 1e-6), "rays contains non-unit-norm data"
    
    assert valid.dtype == np.bool_,   f"valid has dtype {valid.dtype}, expected bool"
    assert img.dtype      == np.float32,   f"img has dtype {img.dtype}, expected np.float32"
    assert rays.dtype  == np.float32, f"rays has dtype   {rays.dtype}, expected np.float32"
    assert e_depth.dtype     == np.float32,   f"e_depth has dtype {e_depth.dtype}, expected np.float32"
