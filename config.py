"""Portable dataset configuration. Set machine-specific paths in config_local.py."""
from pathlib import Path

TREE_WIDTH = 64
TREE_DEPTH = 4
st3d_name = 'structured3D'
hypersim_name = 'hypersim'
wmg_name = 'WMGStereo'
irs_name = 'irs'
rdr2_name = 'rdr2'
ibims_name = 'iBims-1'
nyuv2_name = 'NYU-Depth-V2'
hammer_name = 'HAMMER'
diode_name = 'DIODE'
DATASETS = (st3d_name, hypersim_name, wmg_name, irs_name, rdr2_name,
            ibims_name, nyuv2_name, hammer_name, diode_name)

# Load the optional local configuration without hiding errors inside it.
if __package__:
    from importlib import import_module
    _local_module = f'{__package__}.config_local'
else:
    from importlib import import_module
    _local_module = 'config_local'
try:
    DATASET_PATHS = import_module(_local_module).DATASET_PATHS
except ModuleNotFoundError as exc:
    if exc.name != _local_module:
        raise
    DATASET_PATHS = {}


def get_dataset_paths(name):
    """Return explicitly configured absolute paths; never invent defaults."""
    if name not in DATASET_PATHS:
        raise KeyError(f'No storage paths configured for {name}; edit config_local.py')
    entry = DATASET_PATHS[name]
    result = {}
    for key in ('raw', 'std', 'std_viz'):
        path = Path(entry[key]).expanduser()
        if not path.is_absolute():
            raise ValueError(f'{name}.{key} must be absolute')
        result[key] = path
    raw, std, viz = (result[k].resolve() for k in ('raw', 'std', 'std_viz'))
    for a, b in ((raw, std), (raw, viz), (std, viz)):
        if a == b or a in b.parents or b in a.parents:
            raise ValueError(f'{name}: storage paths must not overlap: {a}, {b}')
    # Compatibility with existing adapters; aliases refer to the same location.
    result.update(fmt=result['std'], fmt_viz=result['std_viz'])
    return result


format_paths = {name: get_dataset_paths(name) for name in DATASET_PATHS}
