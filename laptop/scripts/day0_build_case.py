"""M1 Day-0 CLI: build a validated RAS-mm case package from a DICOM directory."""

from __future__ import annotations

import argparse
from pathlib import Path
import re
import sys

# Ensure repo root and laptop/ are importable when invoked as a script.
_REPO_ROOT = Path(__file__).resolve().parents[2]
_LAPTOP_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_REPO_ROOT), str(_LAPTOP_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from liverpipe.anonymize import anonymize_series_to_dir
from liverpipe.config import DEFAULT_CASES_DIR
from liverpipe.convert import convert_dicom_series_to_nifti
from liverpipe.ingest import scan_dicom_directory
from liverpipe.landmarks import generate_landmarks_file
from liverpipe.logging_setup import setup_case_logging
from liverpipe.masks import clean_binary_mask
from liverpipe.mesh import mask_to_stl_ras
from liverpipe.package import build_case_package
from liverpipe.segment import run_v1_segmentation
from liverpipe.select_series import select_best_series
from liverpipe.validate import validate_case_meshes
from shared.manifest_schema import SAFE_CASE_ID_RE, validate_manifest_file

SOLID_FILL_STRUCTURES = {"skin", "liver", "liver_tumor"}
LARGEST_COMPONENT_STRUCTURES = {"skin", "liver"}


def build_case(
    dicom_dir: Path,
    case_id: str,
    cases_root: Path = DEFAULT_CASES_DIR,
    series_override: str | None = None,
    fast_mode: bool = False,
    device: str = "gpu",
    force: bool = False,
    approve_reviewer: str | None = None,
    write_ready_flag: bool = False,
) -> Path:
    """Run the full Day-0 laptop pipeline for one CT scan and return package path."""
    if not SAFE_CASE_ID_RE.match(case_id):
        raise ValueError(
            f"Invalid case_id {case_id!r}; must match {SAFE_CASE_ID_RE.pattern} (e.g. 'LIVER_0001')."
        )

    case_dir = cases_root / case_id
    logs_dir = case_dir / "logs"
    anon_dir = case_dir / "dicom_anon"
    nifti_dir = case_dir / "nifti"
    masks_raw_dir = case_dir / "masks" / "raw"
    masks_clean_dir = case_dir / "masks" / "clean"
    meshes_dir = case_dir / "meshes"
    quality_dir = case_dir / "quality"
    package_dir = case_dir / "package"

    logger = setup_case_logging(case_id, logs_dir)
    logger.info("=== Starting Day-0 pipeline for %s ===", case_id)

    # 1-2. Ingest (read-only on original DICOM) + Anonymise
    raw_series = scan_dicom_directory(dicom_dir, logger=logger)
    anon_series = anonymize_series_to_dir(raw_series, case_id, anon_dir, force=force, logger=logger)

    # 3. Rule-based series selection
    selected = select_best_series(anon_series, override=series_override, logger=logger)

    # 4. DICOM -> NIfTI (native resolution, never resampled)
    ct_meta = convert_dicom_series_to_nifti(selected.series_dir, nifti_dir, force=force, logger=logger)

    # 5. TotalSegmentator tasks (total roi_subset, liver_vessels, body)
    raw_masks = run_v1_segmentation(
        ct_meta.nifti_path,
        masks_raw_dir,
        fast_mode=fast_mode,
        device=device,
        force=force,
        logger=logger,
    )

    # 6-7. Clean masks + Convert to RAS-mm STLs (VTK only)
    clean_masks: dict[str, Path] = {}
    mesh_stats = {}
    for name, raw_mask_path in raw_masks.items():
        clean_path = masks_clean_dir / f"{name}.nii.gz"
        info = clean_binary_mask(
            name=name,
            raw_mask_path=raw_mask_path,
            clean_mask_path=clean_path,
            keep_largest_only=(name in LARGEST_COMPONENT_STRUCTURES),
            fill_holes=(name in SOLID_FILL_STRUCTURES),
            logger=logger,
        )
        if info.is_empty:
            logger.warning("Mask %s is empty after cleaning; marking unavailable in manifest.", name)
            continue
        clean_masks[name] = clean_path
        stl_path = meshes_dir / f"{name}.stl"
        mesh_stats[name] = mask_to_stl_ras(name, clean_path, stl_path, logger=logger)

    # 8. Validate meshes & write quality/validation.json
    validation_path = quality_dir / "validation.json"
    validation_report = validate_case_meshes(
        case_id=case_id,
        ct_meta=ct_meta,
        mesh_stats=mesh_stats,
        output_path=validation_path,
        logger=logger,
    )

    # Generate RAS-mm landmarks template + auto candidate positions
    landmarks_path = case_dir / "landmarks.json"
    generate_landmarks_file(
        case_id=case_id,
        skin_mask_path=clean_masks["skin"],
        liver_mask_path=clean_masks["liver"],
        output_path=landmarks_path,
        logger=logger,
    )

    # 9-10. Build package folder + manifest
    manifest_path = build_case_package(
        case_id=case_id,
        package_dir=package_dir,
        selected_series=selected,
        mesh_stats=mesh_stats,
        landmarks_path=landmarks_path,
        validation_path=validation_path,
        fast_mode=fast_mode,
        approve_reviewer=approve_reviewer,
        write_ready_flag=write_ready_flag,
        logger=logger,
    )

    if approve_reviewer:
        ok, errs = validate_manifest_file(manifest_path, require_ready_flag=write_ready_flag)
        if not ok:
            raise RuntimeError(f"Manifest validation failed: {errs}")
        logger.info("Manifest validated cleanly (%s).", manifest_path)
    else:
        logger.info("Package built with approval.status='needs_review' (%s).", manifest_path)

    if not validation_report["passed"]:
        logger.warning("Mesh validation reported issues: %s", validation_report["failures"])

    logger.info("=== Finished Day-0 pipeline for %s ===", case_id)
    return package_dir


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Build a RAS-mm liver case package from CT DICOMs.")
    parser.add_argument("dicom_dir", type=Path, help="Input DICOM directory (never modified).")
    parser.add_argument("case_id", type=str, help="Anonymous case code, e.g. LIVER_0001.")
    parser.add_argument("--cases-root", type=Path, default=DEFAULT_CASES_DIR, help="Output cases root.")
    parser.add_argument("--series", type=str, default=None, help="Series override (number, UID, or substring).")
    parser.add_argument("--fast", action="store_true", help="Use TotalSegmentator --fast mode for 'total'.")
    parser.add_argument("--device", type=str, default="gpu", help="TotalSegmentator device (gpu/cpu).")
    parser.add_argument("--force", action="store_true", help="Re-run conversion and segmentation even if cached.")
    parser.add_argument(
        "--approve-demo",
        type=str,
        default=None,
        help="Optional reviewer name to mark package approved for local/demo verification.",
    )
    parser.add_argument(
        "--ready-flag",
        action="store_true",
        help="Write ready.flag (only valid with --approve-demo).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    pkg = build_case(
        dicom_dir=args.dicom_dir,
        case_id=args.case_id,
        cases_root=args.cases_root,
        series_override=args.series,
        fast_mode=args.fast,
        device=args.device,
        force=args.force,
        approve_reviewer=args.approve_demo,
        write_ready_flag=args.ready_flag,
    )
    print(f"Case package ready: {pkg}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
