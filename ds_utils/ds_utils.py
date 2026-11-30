# ds_utils.py
import io
import h5py
import re
import tarfile
import numpy as np
from pathlib import Path

def read_h5(file_path):
    with h5py.File(file_path, 'r') as f:
        return f["dataset"][:].astype(np.float32)

def load_txt(txt_path : Path) -> set[str]:
    if not txt_path.exists():
        return set()
    
    with txt_path.open("r") as f:
        return {line.strip() for line in f if line.strip()}
    
def load_error_txt(error_files_path: Path) -> set[str]:
    """
    only loads items, not error messages.
    """
    if not error_files_path.exists():
        return set()

    with error_files_path.open("r") as f:
        return {
            line.strip().split("\t", 1)[0]
            for line in f
            if line.strip()
        }
    
def append_txt(txt_path: Path, lines: list[str]) -> None:
    with txt_path.open("a") as f:
        for line in lines:
            f.write(line + "\n")
    
def append_processed_files(processed_files_path : Path, provenances : list[str]) -> None:
    append_txt(processed_files_path, provenances)

def append_error_files(error_files_path: Path, provenance: str, err: Exception) -> None:
    append_txt(error_files_path, [f"{provenance}\t{type(err).__name__}: {err}"])

#TODO UPDATE WITH TREE LOGIC
def get_next_shard_index(std_path : Path) -> int:
    """
    Finds existing shard_000000.tar files and returns the next available index.
    """
    pattern = re.compile(r"shard_(\d+)\.tar$")
    max_idx = -1
    
    for p in std_path.glob("shard_*.tar"):
        match = pattern.match(p.name)
        if match is not None:
            max_idx = max(max_idx, int(match.group(1)))

    return max_idx + 1

#TODO delete (used in archive only)
def npz_bytes_from_sample(
        img : np.ndarray,
        ray_dir : np.ndarray,
        e_depth : np.ndarray,
        provenance : str,
) -> bytes:
    """
    Serializes one sample into compressed npz bytes.
    """
    buffer = io.BytesIO()

    np.savez_compressed(
        buffer,
        img=img.astype(np.float32),
        ray_dir = ray_dir.astype(np.float32),
        e_depth = e_depth.astype(np.float32),
        provenance = np.array(provenance),
    )

    buffer.seek(0)

    return buffer.getvalue()

def add_npz_to_tar(
        tar : tarfile.TarFile,
        member_name : str,
        npz_bytes : bytes,
) -> None:
    info = tarfile.TarInfo(name=member_name)
    info.size = len(npz_bytes)

    tar.addfile(
        tarinfo=info,
        fileobj=io.BytesIO(npz_bytes),
    )

def finalize_shard(
        tar : tarfile.TarFile,
        tmp_shard_path : Path,
        final_shard_path : Path,
        processed_files_path : Path,
        shard_provenances: list[str],
) -> None:
    """
    Closes temp tar, atomically moves it to final shard path, then records processed files.
    """
    tar.close()
    tmp_shard_path.replace(final_shard_path)
    append_processed_files(processed_files_path, shard_provenances)

#TODO UPDATE WITH TREE LOGIC
def open_new_shard(std_path: Path, shard_idx: int):

    std_path.mkdir(parents=True, exist_ok=True)

    shards_path = std_path / "shards"
    shards_path.mkdir(parents=True, exist_ok=True)

    tmp_shard_path   = shards_path / f"shard_{shard_idx:06d}.tar.tmp"
    final_shard_path = shards_path / f"shard_{shard_idx:06d}.tar"

    # If an old temporary shard exists, assume it is incomplete from a previous crash
    if tmp_shard_path.exists():

        # Delete the old temporary file before starting fresh
        tmp_shard_path.unlink()

    # Open a new tar archive for writing at the temporary path
    tar = tarfile.open(tmp_shard_path, mode="w")

    # Return the open tar object and both paths
    return tar, tmp_shard_path, final_shard_path