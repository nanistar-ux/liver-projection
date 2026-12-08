"""TotalSegmentator wrapper running V1 tasks on the laptop GPU."""

from __future__ import annotations

import logging
from pathlib import Path
import shutil
import subprocess
import sys

TOTAL_ROI_SUBSET = ["liver", "inferior_vena_cava", "portal_vein_and_splenic_vein"]


def find_totalsegmentator_executable() -> str:
    """Locate ``TotalSegmentator`` CLI in the active Python environment or PATH."""
    exe_dir = Path(sys.executable).resolve().parent
    for name in ("TotalSegmentator.exe", "TotalSegmentator"):
        candidate = exe_dir / name
        if candidate.is_file():
            return str(candidate)
    found = shutil.which("TotalSegmentator")
    if found:
        return found
    raise FileNotFoundError("TotalSegmentator CLI not found in Python Scripts or PATH.")


def get_totalsegmentator_version() -> str:
    """Query installed TotalSegmentator version string."""
    try:
        from importlib.metadata import version

        return version("TotalSegmentator")
    except Exception:
        return "unknown"


def _run_task(
    cli_bin: str,
    ct_nifti: Path,
    out_dir: Path,
    task: str,
    roi_subset: list[str] | None = None,
    fast_mode: bool = False,
    device: str = "gpu",
    logger: logging.Logger | None = None,
) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    cmd = [cli_bin, "-i", str(ct_nifti), "-o", str(out_dir), "-ta", task, "-d", device]
    if task == "total":
        if fast_mode:
            cmd.append("--fast")
        elif roi_subset:
            cmd.extend(["--roi_subset", *roi_subset])

    if logger:
        logger.info("Running TotalSegmentator task=%s: %s", task, " ".join(cmd))

    proc = subprocess.run(cmd, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        tail = (proc.stderr or proc.stdout or "").strip()[-1500:]
        raise RuntimeError(f"TotalSegmentator task {task!r} failed (exit {proc.returncode}): {tail}")


def run_v1_segmentation(
    ct_nifti: Path,
    masks_root: Path,
    fast_mode: bool = False,
    device: str = "gpu",
    force: bool = False,
    logger: logging.Logger | None = None,
) -> dict[str, Path]:
    """Run V1 TotalSegmentator tasks (``total``, ``liver_vessels``, ``body``).

    Returns a mapping from logical structure name to raw NIfTI mask path.
    Idempotent unless ``force=True``.
    """
    cli_bin = find_totalsegmentator_executable()
    total_dir = masks_root / "total"
    vessels_dir = masks_root / "liver_vessels"
    body_dir = masks_root / "body"

    expected_total = [total_dir / f"{roi}.nii.gz" for roi in TOTAL_ROI_SUBSET]
    if force or not all(p.is_file() for p in expected_total):
        _run_task(
            cli_bin,
            ct_nifti,
            total_dir,
            task="total",
            roi_subset=TOTAL_ROI_SUBSET,
            fast_mode=fast_mode,
            device=device,
            logger=logger,
        )
    elif logger:
        logger.info("Reusing existing TotalSegmentator 'total' masks in %s", total_dir)

    expected_vessels = [vessels_dir / "liver_vessels.nii.gz", vessels_dir / "liver_tumor.nii.gz"]
    if force or not all(p.is_file() for p in expected_vessels):
        _run_task(
            cli_bin,
            ct_nifti,
            vessels_dir,
            task="liver_vessels",
            device=device,
            logger=logger,
        )
    elif logger:
        logger.info("Reusing existing TotalSegmentator 'liver_vessels' masks in %s", vessels_dir)

    body_candidates = [body_dir / "body_trunc.nii.gz", body_dir / "skin.nii.gz", body_dir / "body.nii.gz"]
    if force or not any(p.is_file() for p in body_candidates):
        _run_task(
            cli_bin,
            ct_nifti,
            body_dir,
            task="body",
            device=device,
            logger=logger,
        )
    elif logger:
        logger.info("Reusing existing TotalSegmentator 'body' masks in %s", body_dir)

    if logger:
        for sub in (total_dir, vessels_dir, body_dir):
            files = sorted(p.name for p in sub.glob("*.nii.gz"))
            logger.info("Task output [%s]: %s", sub.name, files)

    resolved: dict[str, Path] = {}
    mapping = {
        "liver": total_dir / "liver.nii.gz",
        "portal_splenic_vein": total_dir / "portal_vein_and_splenic_vein.nii.gz",
        "ivc": total_dir / "inferior_vena_cava.nii.gz",
        "liver_vessels": vessels_dir / "liver_vessels.nii.gz",
        "liver_tumor": vessels_dir / "liver_tumor.nii.gz",
    }
    for name, path in mapping.items():
        if path.is_file():
            resolved[name] = path

    # Prefer solid body_trunc mask for closed-volume skin mesh; fall back to skin/body if needed.
    for candidate in (body_dir / "body_trunc.nii.gz", body_dir / "skin.nii.gz", body_dir / "body.nii.gz"):
        if candidate.is_file():
            resolved["skin"] = candidate
            break

    return resolved
