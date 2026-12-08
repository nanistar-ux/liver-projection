"""DICOM ingestion and basic CT validation (read-only on source files)."""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
import logging
from pathlib import Path

import pydicom
from pydicom.errors import InvalidDicomError


@dataclass(frozen=True)
class SeriesSummary:
    """De-identified metadata summary for a discovered DICOM series."""

    series_uid: str
    series_number: str
    series_description: str
    modality: str
    slice_thickness_mm: float | None
    image_type: tuple[str, ...]
    has_contrast_agent: bool
    file_paths: tuple[Path, ...]

    @property
    def slice_count(self) -> int:
        return len(self.file_paths)


def _safe_float(value: object) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def scan_dicom_directory(
    source_dir: Path,
    logger: logging.Logger | None = None,
) -> list[SeriesSummary]:
    """Scan ``source_dir`` recursively for valid CT DICOM series without modifying originals.

    Args:
        source_dir: Root directory containing input DICOM files.
        logger: Optional logger; never logs patient-identifying tags.

    Returns:
        List of ``SeriesSummary`` objects grouped by ``SeriesInstanceUID``.

    Raises:
        FileNotFoundError: If ``source_dir`` does not exist.
        ValueError: If no valid CT DICOM files are found.
    """
    if not source_dir.is_dir():
        raise FileNotFoundError(f"DICOM source directory not found: {source_dir}")

    grouped_files: dict[str, list[Path]] = defaultdict(list)
    first_headers: dict[str, pydicom.Dataset] = {}
    skipped_non_ct = 0
    skipped_invalid = 0

    for path in sorted(source_dir.rglob("*")):
        if not path.is_file():
            continue
        try:
            ds = pydicom.dcmread(path, stop_before_pixels=True, force=False)
        except (InvalidDicomError, OSError):
            skipped_invalid += 1
            continue

        modality = str(getattr(ds, "Modality", "")).strip().upper()
        if modality != "CT":
            skipped_non_ct += 1
            continue

        series_uid = str(getattr(ds, "SeriesInstanceUID", "")).strip()
        if not series_uid:
            skipped_invalid += 1
            continue

        grouped_files[series_uid].append(path)
        if series_uid not in first_headers:
            first_headers[series_uid] = ds

    if not grouped_files:
        raise ValueError(
            f"No valid CT DICOM series found in {source_dir} "
            f"(skipped_non_ct={skipped_non_ct}, skipped_invalid={skipped_invalid})."
        )

    summaries: list[SeriesSummary] = []
    for series_uid, paths in grouped_files.items():
        ds = first_headers[series_uid]
        raw_img_type = getattr(ds, "ImageType", []) or []
        img_type = tuple(str(x).strip().upper() for x in raw_img_type)
        contrast_val = str(getattr(ds, "ContrastBolusAgent", "")).strip()
        summaries.append(
            SeriesSummary(
                series_uid=series_uid,
                series_number=str(getattr(ds, "SeriesNumber", "")).strip(),
                series_description=str(getattr(ds, "SeriesDescription", "")).strip(),
                modality="CT",
                slice_thickness_mm=_safe_float(getattr(ds, "SliceThickness", None)),
                image_type=img_type,
                has_contrast_agent=bool(contrast_val),
                file_paths=tuple(paths),
            )
        )

    summaries.sort(key=lambda s: (int(s.series_number) if s.series_number.isdigit() else 99999, -s.slice_count))
    if logger:
        logger.info(
            "Ingest scanned %s: found %d CT series (%d total CT slices).",
            source_dir,
            len(summaries),
            sum(s.slice_count for s in summaries),
        )
    return summaries
