"""Binary mask cleaning in NumPy/SciPy preserving native NIfTI RAS affine."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path

import nibabel as nib
import numpy as np
from scipy import ndimage


@dataclass(frozen=True)
class CleanedMaskInfo:
    """Statistics for a cleaned binary segmentation mask."""

    name: str
    raw_path: Path
    clean_path: Path
    raw_voxels: int
    clean_voxels: int
    voxel_volume_mm3: float
    clean_volume_mm3: float
    is_empty: bool


def clean_binary_mask(
    name: str,
    raw_mask_path: Path,
    clean_mask_path: Path,
    keep_largest_only: bool = False,
    min_component_volume_mm3: float = 100.0,
    fill_holes: bool = False,
    logger: logging.Logger | None = None,
) -> CleanedMaskInfo:
    """Clean small disconnected islands and optional interior holes in a mask.

    Native voxel grid and RAS affine are preserved untouched.
    """
    img = nib.load(str(raw_mask_path))
    data = img.get_fdata() > 0.5
    affine = np.asarray(img.affine, dtype=float)
    voxel_vol_mm3 = float(abs(np.linalg.det(affine[:3, :3])))
    raw_voxels = int(data.sum())

    if raw_voxels == 0:
        clean_data = np.zeros(data.shape, dtype=np.uint8)
    else:
        labeled, num_features = ndimage.label(data)
        if num_features == 0:
            clean_data = np.zeros(data.shape, dtype=np.uint8)
        else:
            counts = np.bincount(labeled.ravel())
            counts[0] = 0
            if keep_largest_only:
                largest_label = int(counts.argmax())
                clean_bool = labeled == largest_label
            else:
                min_voxels = max(1, int(round(min_component_volume_mm3 / max(voxel_vol_mm3, 1e-6))))
                keep_labels = np.where(counts >= min_voxels)[0]
                if len(keep_labels) == 0:
                    # Retain the largest component if all fall slightly under threshold
                    keep_labels = np.array([int(counts.argmax())])
                clean_bool = np.isin(labeled, keep_labels)

            if fill_holes and clean_bool.any():
                clean_bool = ndimage.binary_fill_holes(clean_bool)
            clean_data = clean_bool.astype(np.uint8)

    clean_voxels = int(clean_data.sum())
    clean_vol_mm3 = float(clean_voxels * voxel_vol_mm3)

    clean_mask_path.parent.mkdir(parents=True, exist_ok=True)
    out_img = nib.Nifti1Image(clean_data, affine, img.header.copy())
    out_img.set_data_dtype(np.uint8)
    nib.save(out_img, str(clean_mask_path))

    info = CleanedMaskInfo(
        name=name,
        raw_path=raw_mask_path,
        clean_path=clean_mask_path,
        raw_voxels=raw_voxels,
        clean_voxels=clean_voxels,
        voxel_volume_mm3=voxel_vol_mm3,
        clean_volume_mm3=clean_vol_mm3,
        is_empty=(clean_voxels == 0),
    )
    if logger:
        logger.info(
            "Cleaned mask %-20s: raw_vox=%d -> clean_vox=%d (%.1f mL)",
            name,
            raw_voxels,
            clean_voxels,
            clean_vol_mm3 / 1000.0,
        )
    return info
