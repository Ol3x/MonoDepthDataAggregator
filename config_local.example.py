"""Copy to config_local.py and edit the paths for your local datasets.

Use absolute paths. Each role can live on a separate volume. Keep output paths
outside every configured raw root and remove entries for unconfigured datasets.
"""

from pathlib import Path

root = Path.home() / "datasets"


def paths(root, name):
    return {
        "raw": root / "raw" / name,
        "std": root / "std" / name,
        "std_viz": root / "std_viz" / name,
    }


dataset_paths = {
    "structured3D": paths(root, "structured3D"),
    "hypersim": paths(root, "hypersim"),
    "WMGStereo": paths(root, "WMGStereo"),
    "irs": paths(root, "irs"),
    "rdr2": paths(root, "rdr2"),
    "iBims-1": paths(root, "iBims-1"),
    "NYU-Depth-V2": paths(root, "NYU-Depth-V2"),
    "HAMMER": paths(root, "HAMMER"),
    "DIODE": paths(root, "DIODE"),
    "TartanAir": paths(root, "tartanair"),
    "UrbanSyn": paths(root, "UrbanSyn"),
    "UnrealStereo4K": paths(root, "UnrealStereo4K"),
    "vkitti2": paths(root, "vkitti2"),
}
