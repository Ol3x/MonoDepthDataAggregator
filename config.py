from pathlib import Path

MAX_E_DEPTH    = 25.0
MIN_E_DEPTH    = 0.1
TREE_WIDTH     = 64
TREE_DEPTH     = 4 # directory levels
SHARD_SIZE     = 64
MAX_COMPONENTS = 3

PROCESSED_HEIGHT = 768
PROCESSED_WIDTH  = 1024

ssd_0 = Path("/run/media/olx/extssd/datasets")
ssd_1 = Path("/home/olx/datasets")
hdd_1 = Path("/run/media/olx/gdrive22tb/datasets")
hdd_2 = Path("/mnt/hdd/datasets")

st3d_name       = "structured3D"
hypersim_name   = "hypersim"
wmg_indoor_name = "WMGStereo-Indoor"
irs_name        = "irs"
rdr2_name       = "rdr2"

ibims_name  = "iBims-1"
nyuv2_name  = "NYU-Depth-V2"
hammer_name = "HAMMER"
diode_name  = "DIODE-Indoor" # Raw name is just "DIODE" but we name the formatted version "DIODE-Indoor" because it's only indoor samples.
diode_outdoor_name = "DIODE-Outdoor"

standardize_paths = { # file formating, filtering and conversion into a universal camera model, mostly used for train/val splits, but also for benchmarks
    hypersim_name : {
        "raw"     : hdd_1 / "raw"     / hypersim_name,
        "std"     : hdd_1 / "std"     / hypersim_name,
        "std_viz" : hdd_1 / "std_viz" / hypersim_name,
    },
    wmg_indoor_name : {
        "raw"     : hdd_1 / "raw"     / wmg_indoor_name,
        "std"     : hdd_1 / "std"     / wmg_indoor_name,
        "std_viz" : hdd_1 / "std_viz" / wmg_indoor_name,
    },
    rdr2_name : {
        "raw"     : hdd_2 / "raw"     / rdr2_name,
        "std"     : hdd_2 / "std"     / rdr2_name,
        "std_viz" : hdd_2 / "std_viz" / rdr2_name,
    }
}

format_paths = { # only file formating, no modification of the data, ideal for zero-shot benchmarks
    ibims_name : {
        "raw"     : hdd_1 / "raw"     / ibims_name,
        "fmt"     : hdd_1 / "fmt"     / ibims_name,
        "fmt_viz" : hdd_1 / "fmt_viz" / ibims_name,
    },
    nyuv2_name : {
        "raw"     : hdd_1 / "raw"     / nyuv2_name,
        "fmt"     : hdd_1 / "fmt"     / nyuv2_name,
        "fmt_viz" : hdd_1 / "fmt_viz" / nyuv2_name,
    },
    hammer_name : {
        "raw"     : hdd_1 / "raw"     / hammer_name,
        "fmt"     : hdd_1 / "fmt"     / hammer_name,
        "fmt_viz" : hdd_1 / "fmt_viz" / hammer_name,
    },
    diode_name : {
        "raw"     : hdd_1 / "raw"     / diode_name.split("-")[0],
        "fmt"     : hdd_1 / "fmt"     / diode_name,
        "fmt_viz" : hdd_1 / "fmt_viz" / diode_name,
    },
    diode_outdoor_name : {
        "raw"     : hdd_1 / "raw"     / "DIODE",
        "fmt"     : hdd_1 / "fmt"     / diode_outdoor_name,
        "fmt_viz" : hdd_1 / "fmt_viz" / diode_outdoor_name,
    },
    wmg_indoor_name : {
        "raw"     : hdd_1 / "raw"     / wmg_indoor_name,
        "fmt"     : hdd_1 / "fmt"     / wmg_indoor_name,
        "fmt_viz" : hdd_1 / "fmt_viz" / wmg_indoor_name,
    },
}

processed_paths = {
    hypersim_name : {
        "train" : Path("/run/media/olx/gdrive22tb/datasets/processed/hypersim/train"),
        "val"   : Path("/run/media/olx/gdrive22tb/datasets/processed/hypersim/val"),
        "test"  : Path("/run/media/olx/gdrive22tb/datasets/processed/hypersim/test"),
    },
    "mixed" : {
        "train" : Path("/run/media/olx/extssd/datasets/processed/mixed/train"),
    }

    #DEBUG
    # hypersim_name : {
    #     "train" : Path("/run/media/olx/extssd/datasets/processed_small_64/hypersim/train"),
    #     "val"   : Path("/run/media/olx/extssd/datasets/processed_small_64/hypersim/val"),
    #     "test"  : Path("/run/media/olx/extssd/datasets/processed_small_64/hypersim/test"),
    # },
    # "mixed" : {
    #     "train" : Path("/run/media/olx/extssd/datasets/processed_small_64/mixed/train"),
    # }


}

SPLITS_TO_MIX_PATHS = [
    processed_paths[hypersim_name]["train"],
    processed_paths[hypersim_name]["val"],
]