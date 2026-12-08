"""RAS-millimetre skin landmark candidate estimator and template writer."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import nibabel as nib
import numpy as np


def _voxel_indices_to_ras(affine: np.ndarray, ijk: np.ndarray) -> np.ndarray:
    """Transform (N, 3) voxel indices to (N, 3) RAS mm coordinates."""
    ones = np.ones((len(ijk), 1), dtype=float)
    hom = np.hstack([ijk.astype(float), ones])
    return (affine @ hom.T).T[:, :3]


def _pick_anterior_skin_point(
    skin_ras: np.ndarray,
    target_r: float,
    target_s: float,
    window_r_mm: float = 20.0,
    window_s_mm: float = 15.0,
) -> list[float]:
    """Pick the most anterior (+A in RAS) skin voxel near (target_r, target_s)."""
    mask = (np.abs(skin_ras[:, 0] - target_r) <= window_r_mm) & (
        np.abs(skin_ras[:, 2] - target_s) <= window_s_mm
    )
    subset = skin_ras[mask]
    if len(subset) == 0:
        # Fall back to closest point in (R, S) plane among top anterior half
        dist2 = (skin_ras[:, 0] - target_r) ** 2 + (skin_ras[:, 2] - target_s) ** 2
        nearest_idx = np.argsort(dist2)[: min(50, len(skin_ras))]
        subset = skin_ras[nearest_idx]

    # Take top 95th-percentile anterior (+Y in RAS) points and average for stability
    a_thresh = np.percentile(subset[:, 1], 95.0)
    anterior_pts = subset[subset[:, 1] >= a_thresh]
    pt = anterior_pts.mean(axis=0)
    return [round(float(pt[0]), 2), round(float(pt[1]), 2), round(float(pt[2]), 2)]


def generate_landmarks_file(
    case_id: str,
    skin_mask_path: Path,
    liver_mask_path: Path,
    output_path: Path,
    logger: logging.Logger | None = None,
) -> dict[str, Any]:
    """Generate ``landmarks.json`` in RAS mm with candidate skin landmarks.

    The four anatomical markers (``xiphoid``, ``umbilicus``, ``rib_left``,
    ``rib_right``) are estimated on the anterior (+A) surface of the skin/body
    mask relative to the liver RAS bounding box. A human reviewer should verify
    or adjust them before final clinical-demo approval.
    """
    skin_img = nib.load(str(skin_mask_path))
    skin_ijk = np.argwhere(skin_img.get_fdata() > 0.5)
    if len(skin_ijk) == 0:
        raise ValueError(f"Skin/body mask is empty: {skin_mask_path}")
    skin_ras = _voxel_indices_to_ras(np.asarray(skin_img.affine, dtype=float), skin_ijk)

    liver_img = nib.load(str(liver_mask_path))
    liver_ijk = np.argwhere(liver_img.get_fdata() > 0.5)
    if len(liver_ijk) == 0:
        raise ValueError(f"Liver mask is empty: {liver_mask_path}")
    liver_ras = _voxel_indices_to_ras(np.asarray(liver_img.affine, dtype=float), liver_ijk)

    body_r_min, _, body_s_min = skin_ras.min(axis=0)
    body_r_max, _, body_s_max = skin_ras.max(axis=0)
    body_r_mid = 0.5 * (body_r_min + body_r_max)
    body_width_r = body_r_max - body_r_min

    liver_s_min = float(liver_ras[:, 2].min())
    liver_s_max = float(liver_ras[:, 2].max())
    liver_s_mid = 0.5 * (liver_s_min + liver_s_max)

    xiphoid_s = min(body_s_max - 10.0, liver_s_max)
    umbilicus_s = max(body_s_min + 15.0, liver_s_min - 40.0)
    rib_offset_r = 0.28 * body_width_r

    # RAS: +R is patient right, -R is patient left, +A is anterior, +S is superior.
    candidates = {
        "xiphoid": _pick_anterior_skin_point(skin_ras, body_r_mid, xiphoid_s),
        "umbilicus": _pick_anterior_skin_point(skin_ras, body_r_mid, umbilicus_s),
        "rib_right": _pick_anterior_skin_point(skin_ras, body_r_mid + rib_offset_r, liver_s_mid),
        "rib_left": _pick_anterior_skin_point(skin_ras, body_r_mid - rib_offset_r, liver_s_mid),
    }

    payload: dict[str, Any] = {
        "case_id": case_id,
        "coordinates": {"frame": "RAS", "units": "mm"},
        "status": "candidate_auto",
        "note": "Auto-estimated anterior skin surface positions in RAS mm; verify/edit in review before projection.",
        "landmarks": candidates,
        "optional_target": None,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)
        handle.write("\n")

    if logger:
        logger.info("Generated candidate landmarks.json (RAS mm): %s", candidates)
    return payload
