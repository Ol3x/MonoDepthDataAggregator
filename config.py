"""Load and validate the machine-specific dataset storage paths."""

from pathlib import Path

TREE_WIDTH = 64
TREE_DEPTH = 4

st3d_name = "structured3D"
hypersim_name = "hypersim"
wmg_name = "WMGStereo"
irs_name = "irs"
rdr2_name = "rdr2"
ibims_name = "iBims-1"
nyuv2_name = "NYU-Depth-V2"
hammer_name = "HAMMER"
diode_name = "DIODE"
tartanair_name = "TartanAir"
urbansyn_name = "UrbanSyn"
unrealstereo4k_name = "UnrealStereo4K"
vkitti2_name = "vkitti2"

DATASETS = (
    st3d_name,
    hypersim_name,
    wmg_name,
    irs_name,
    rdr2_name,
    ibims_name,
    nyuv2_name,
    hammer_name,
    diode_name,
    tartanair_name,
    urbansyn_name,
    unrealstereo4k_name,
    vkitti2_name,
)

try:
    from config_local import dataset_paths
except ModuleNotFoundError as exc:
    if exc.name != "config_local":
        raise
    dataset_paths = {}


def get_dataset_paths(root: Path, name: str):
    return {
        "raw": root / "raw" / name,
        "std": root / "std" / name,
        "std_viz": root / "std_viz" / name,
    }


def _paths_overlap(first: Path, second: Path) -> bool:
    return first == second or first in second.parents or second in first.parents


def _validate_dataset_paths(configured):
    roles = ("raw", "std", "std_viz")
    paths = {}
    resolved = {}
    for name, entry in configured.items():
        if name not in DATASETS:
            raise ValueError(f"Unknown dataset: {name}")
        if set(entry) != set(roles):
            raise ValueError(f"{name} must configure raw, std and std_viz")

        paths[name] = {}
        resolved[name] = {}
        for role in roles:
            try:
                path = Path(entry[role]).expanduser()
            except (TypeError, RuntimeError) as exc:
                raise ValueError(f"{name}.{role} must be a usable filesystem path") from exc
            if not path.is_absolute():
                raise ValueError(f"{name}.{role} must be an absolute path")
            paths[name][role] = path
            try:
                try:
                    resolved[name][role] = path.resolve(strict=True)
                except FileNotFoundError:
                    resolved[name][role] = path.resolve()
            except (OSError, RuntimeError, ValueError) as exc:
                raise ValueError(f"Cannot resolve {name}.{role}: {exc}") from exc

    for name, entry in resolved.items():
        if _paths_overlap(entry["std"], entry["std_viz"]):
            raise ValueError(f"{name}.std overlaps {name}.std_viz")
        for role in ("std", "std_viz"):
            for raw_name, raw_entry in resolved.items():
                if _paths_overlap(entry[role], raw_entry["raw"]):
                    raise ValueError(f"{name}.{role} overlaps {raw_name}.raw")

    return paths


dataset_paths = _validate_dataset_paths(dataset_paths)
