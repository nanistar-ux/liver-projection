"""DICOM anonymisation creating clean de-identified copies per case."""

from __future__ import annotations

import copy
import hashlib
import json
import logging
from pathlib import Path
import shutil

import pydicom

from liverpipe.ingest import SeriesSummary

# Tags cleared or replaced so no real patient/study identifiers survive.
TAGS_TO_BLANK = (
    "PatientBirthDate",
    "PatientBirthTime",
    "PatientSex",
    "PatientAge",
    "PatientSize",
    "PatientWeight",
    "PatientAddress",
    "OtherPatientIDs",
    "OtherPatientNames",
    "EthnicGroup",
    "InstitutionName",
    "InstitutionAddress",
    "InstitutionalDepartmentName",
    "ReferringPhysicianName",
    "ReferringPhysicianAddress",
    "ReferringPhysicianTelephoneNumbers",
    "PerformingPhysicianName",
    "OperatorsName",
    "NameOfPhysiciansReadingStudy",
    "RequestingPhysician",
    "AccessionNumber",
    "StudyID",
    "StationName",
    "DeviceSerialNumber",
    "StudyDate",
    "SeriesDate",
    "AcquisitionDate",
    "ContentDate",
    "StudyTime",
    "SeriesTime",
    "AcquisitionTime",
    "ContentTime",
    "StudyComments",
    "ImageComments",
)


def _deterministic_uid(case_id: str, original_uid: str) -> str:
    """Derive a valid deterministic DICOM 2.25.<int> UID without leaking the original UID."""
    digest_int = int.from_bytes(
        hashlib.sha256(f"{case_id}:{original_uid}".encode("utf-8")).digest()[:16],
        byteorder="big",
    )
    return f"2.25.{digest_int}"


def anonymize_dataset(ds: pydicom.Dataset, case_id: str) -> pydicom.Dataset:
    """Return an anonymised deep copy of a pydicom Dataset tagged with ``case_id``."""
    anon = copy.deepcopy(ds)
    anon.remove_private_tags()

    for tag_name in TAGS_TO_BLANK:
        if tag_name in anon:
            anon[tag_name].value = ""

    anon.PatientName = case_id
    anon.PatientID = case_id

    for uid_tag in ("StudyInstanceUID", "SeriesInstanceUID", "SOPInstanceUID", "FrameOfReferenceUID"):
        if uid_tag in anon and anon[uid_tag].value:
            anon[uid_tag].value = _deterministic_uid(case_id, str(anon[uid_tag].value))

    if hasattr(anon, "file_meta") and "MediaStorageSOPInstanceUID" in anon.file_meta:
        if "SOPInstanceUID" in anon:
            anon.file_meta.MediaStorageSOPInstanceUID = anon.SOPInstanceUID

    return anon


def anonymize_series_to_dir(
    series_list: list[SeriesSummary],
    case_id: str,
    anon_root: Path,
    force: bool = False,
    logger: logging.Logger | None = None,
) -> list[SeriesSummary]:
    """Write anonymised copies of all discovered series into ``anon_root``.

    Original DICOM files are never modified. Reuses existing anonymised slices
    when ``force=False`` and the cached series inventory matches.
    """
    cache_index = anon_root / "_anon_index.json"
    expected_sig = [
        {
            "anon_uid": _deterministic_uid(case_id, s.series_uid),
            "series_number": s.series_number,
            "series_description": s.series_description,
            "slice_count": s.slice_count,
        }
        for s in series_list
    ]
    if not force and cache_index.is_file():
        try:
            cached = json.loads(cache_index.read_text(encoding="utf-8"))
            if cached.get("case_id") == case_id and cached.get("series") == expected_sig:
                reused: list[SeriesSummary] = []
                all_present = True
                for idx, s in enumerate(series_list, start=1):
                    sdir = anon_root / f"series_{idx:02d}"
                    files = tuple(sorted(sdir.glob("slice_*.dcm")))
                    if len(files) != s.slice_count:
                        all_present = False
                        break
                    reused.append(
                        SeriesSummary(
                            series_uid=expected_sig[idx - 1]["anon_uid"],
                            series_number=s.series_number,
                            series_description=s.series_description,
                            modality=s.modality,
                            slice_thickness_mm=s.slice_thickness_mm,
                            image_type=s.image_type,
                            has_contrast_agent=s.has_contrast_agent,
                            file_paths=files,
                        )
                    )
                if all_present:
                    if logger:
                        logger.info("Reusing existing anonymised DICOM series in %s", anon_root)
                    return reused
        except (OSError, json.JSONDecodeError):
            pass

    if anon_root.exists():
        shutil.rmtree(anon_root)
    anon_root.mkdir(parents=True, exist_ok=True)

    anon_summaries: list[SeriesSummary] = []
    for idx, series in enumerate(series_list, start=1):
        folder_name = f"series_{idx:02d}"
        series_dir = anon_root / folder_name
        series_dir.mkdir(parents=True, exist_ok=True)

        written_paths: list[Path] = []
        anon_series_uid = _deterministic_uid(case_id, series.series_uid)
        for slice_idx, src_path in enumerate(series.file_paths, start=1):
            ds = pydicom.dcmread(src_path)
            anon_ds = anonymize_dataset(ds, case_id)
            out_path = series_dir / f"slice_{slice_idx:05d}.dcm"
            anon_ds.save_as(out_path, enforce_file_format=True)
            written_paths.append(out_path)

        anon_summaries.append(
            SeriesSummary(
                series_uid=anon_series_uid,
                series_number=series.series_number,
                series_description=series.series_description,
                modality=series.modality,
                slice_thickness_mm=series.slice_thickness_mm,
                image_type=series.image_type,
                has_contrast_agent=series.has_contrast_agent,
                file_paths=tuple(written_paths),
            )
        )
        if logger:
            logger.info(
                "Anonymised %s (%s, %d slices) -> %s",
                folder_name,
                series.series_description or "no_desc",
                len(written_paths),
                series_dir,
            )

    cache_index.write_text(
        json.dumps({"case_id": case_id, "series": expected_sig}, indent=2),
        encoding="utf-8",
    )
    return anon_summaries
