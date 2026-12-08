"""DICOM-to-NIfTI conversion via dcm2niix without pre-resampling."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path
import shutil
import subprocess
import sys

import nibabel as nib
import numpy as np


@dataclass(frozen=True)
class NiftiMetadata:
    """Geometry summary of the converted native CT NIfTI volume."""

    nifti_path: Path
    shape: tuple[int, int, int]
    voxel_sizes_mm: tuple[float, float, float]
    affine_ras: list[list[float]]
    affine_det: float
    ras_bounds_min_mm: tuple[float, float, float]
    ras_bounds_max_mm: tuple[float, float, float]


def find_dcm2niix_executable() -> str:
    """Locate ``dcm2niix`` on PATH or alongside the active Python executable."""
    exe_dir = Path(sys.executable).resolve().parent
    for name in ("dcm2niix.exe", "dcm2niix"):
        candidate = exe_dir / name
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("dcm2niix")
    if found:
        return found
    raise FileNotFoundError("dcm2niix executable not found on PATH or in Python Scripts directory.")


def inspect_nifti_geometry(nifti_path: Path) -> NiftiMetadata:
    """Inspect NIfTI dimensions, voxel sizes, and RAS bounding box."""
    img = nib.load(str(nifti_path))
    shape_full = img.shape
    if len(shape_full) < 3:
        raise ValueError(f"Expected 3D NIfTI volume, got shape {shape_full} at {nifti_path}")
    nx, ny, nz = int(shape_full[0]), int(shape_full[1]), int(shape_full[2])
    zooms = tuple(float(z) for z in img.header.get_zooms()[:3])
    affine = np.asarray(img.affine, dtype=float)
    det = float(np.linalg.det(affine[:3, :3]))

    # Transform all 8 voxel-index corners to RAS mm (Rules 3 & 4: native geometry, RAS mm).
    corners_ijk = np.array(
        [
            [i, j, k, 1.0]
            for i in (0, nx - 1)
            for j in (0, ny - 1)
            for k in (0, nz - 1)
        ],
        dtype=float,
    )
    corners_ras = (affine @ corners_ijk.T).T[:, :3]
    bmin = tuple(float(x) for x in corners_ras.min(axis=0))
    bmax = tuple(float(x) for x in corners_ras.max(axis=0))

    return NiftiMetadata(
        nifti_path=nifti_path,
        shape=(nx, ny, nz),
        voxel_sizes_mm=(zooms[0], zooms[1], zooms[2]),
        affine_ras=affine.tolist(),
        affine_det=det,
        ras_bounds_min_mm=bmin,
        ras_bounds_max_mm=bmax,
    )


def convert_dicom_series_to_nifti(
    series_dir: Path,
    output_dir: Path,
    force: bool = False,
    logger: logging.Logger | None = None,
) -> NiftiMetadata:
    """Convert an anonymised DICOM series folder to ``ct.nii.gz`` using ``dcm2niix``.

    Keeps native CT resolution (never resamples before TotalSegmentator).
    Idempotent unless ``force=True``.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    target_nii = output_dir / "ct.nii.gz"

    if target_nii.is_file() and not force:
        meta = inspect_nifti_geometry(target_nii)
        if logger:
            logger.info("Reusing existing NIfTI %s (shape=%s, det=%.3f)", target_nii, meta.shape, meta.affine_det)
        return meta

    for old in output_dir.glob("ct*"):
        if old.is_file():
            old.unlink()

    dcm2niix_bin = find_dcm2niix_executable()
    cmd = [
        dcm2niix_bin,
        "-z",
        "y",
        "-b",
        "y",
        "-f",
        "ct",
        "-o",
        str(output_dir),
        str(series_dir),
    ]
    if logger:
        logger.info("Running dcm2niix: %s", " ".join(cmd))

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"dcm2niix failed (exit {proc.returncode}): {proc.stderr or proc.stdout}")

    if not target_nii.is_file():
        candidates = sorted(output_dir.glob("ct*.nii.gz"))
        if not candidates:
            raise FileNotFoundError(f"dcm2niix produced no .nii.gz in {output_dir}")
        candidates[0].rename(target_nii)

    meta = inspect_nifti_geometry(target_nii)
    if logger:
        logger.info(
            "Converted CT NIfTI: shape=%s, voxel_mm=(%.3f, %.3f, %.3f), RAS_det=%.3f, bounds=[%s .. %s]",
            meta.shape,
            *meta.voxel_sizes_mm,
            meta.affine_det,
            tuple(round(v, 1) for v in meta.ras_bounds_min_mm),
            tuple(round(v, 1) for v in meta.ras_bounds_max_mm),
        )
    return meta
