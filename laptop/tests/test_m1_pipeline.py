"""Unit tests for M1 modules: anonymize, select_series, masks, mesh, validate, landmarks."""

from __future__ import annotations

from pathlib import Path

import nibabel as nib
import numpy as np
import pydicom
from pydicom.dataset import Dataset, FileMetaDataset
from pydicom.uid import ExplicitVRLittleEndian, CTImageStorage
import pytest

from liverpipe.anonymize import anonymize_dataset
from liverpipe.convert import inspect_nifti_geometry
from liverpipe.ingest import SeriesSummary
from liverpipe.landmarks import generate_landmarks_file
from liverpipe.masks import clean_binary_mask
from liverpipe.mesh import mask_to_stl_ras
from liverpipe.select_series import select_best_series
from liverpipe.validate import validate_case_meshes


def _make_dummy_series(
    uid: str,
    num: str,
    desc: str,
    thickness: float,
    count: int = 461,
    contrast: bool = True,
    image_type: tuple[str, ...] = ("DERIVED", "PRIMARY", "AXIAL"),
) -> SeriesSummary:
    return SeriesSummary(
        series_uid=uid,
        series_number=num,
        series_description=desc,
        modality="CT",
        slice_thickness_mm=thickness,
        image_type=image_type,
        has_contrast_agent=contrast,
        file_paths=(Path(f"/fake/{num}/0001.dcm"),) * count,
    )


def test_anonymize_strips_identifiers_without_mutating_input() -> None:
    ds = Dataset()
    ds.file_meta = FileMetaDataset()
    ds.file_meta.TransferSyntaxUID = ExplicitVRLittleEndian
    ds.file_meta.MediaStorageSOPClassUID = CTImageStorage
    ds.file_meta.MediaStorageSOPInstanceUID = "1.2.3.4"
    ds.PatientName = "REAL^PATIENT"
    ds.PatientID = "REAL_ID_999"
    ds.InstitutionName = "Test Hospital"
    ds.PatientBirthDate = "19800101"
    ds.StudyInstanceUID = "1.2.840.10008.1"
    ds.SeriesInstanceUID = "1.2.840.10008.2"
    ds.SOPInstanceUID = "1.2.840.10008.3"
    ds.add_new((0x0011, 0x1010), "LO", "private_secret")

    anon = anonymize_dataset(ds, "LIVER_0001")
    assert str(ds.PatientName) == "REAL^PATIENT"
    assert str(anon.PatientName) == "LIVER_0001"
    assert str(anon.PatientID) == "LIVER_0001"
    assert anon.InstitutionName == ""
    assert anon.PatientBirthDate == ""
    assert (0x0011, 0x1010) not in anon
    assert str(anon.StudyInstanceUID) != "1.2.840.10008.1"
    assert str(anon.StudyInstanceUID) == str(anonymize_dataset(ds, "LIVER_0001").StudyInstanceUID)


def test_select_best_series_picks_portal_150mm_and_supports_override() -> None:
    series = [
        _make_dummy_series("1", "1", "Surview", 0.625, count=2, contrast=False, image_type=("LOCALIZER",)),
        _make_dummy_series("2", "3", "Plain THIN", 1.50, contrast=False),
        _make_dummy_series("3", "11", "Arterial THIN", 1.50, contrast=True),
        _make_dummy_series("4", "12", "Portal THIN", 1.50, contrast=True),
        _make_dummy_series("5", "13", "Venous THIN", 1.50, contrast=True),
    ]
    sel = select_best_series(series)
    assert sel.phase == "portal_venous"
    assert sel.series.series_number == "12"
    assert sel.slice_thickness_mm == pytest.approx(1.50)

    sel_override = select_best_series(series, override="11")
    assert sel_override.series.series_number == "11"
    assert sel_override.phase == "arterial"


@pytest.mark.parametrize("det_sign", [1.0, -1.0])
def test_mask_to_stl_ras_volume_bounds_and_normals(tmp_path: Path, det_sign: float) -> None:
    shape = (40, 40, 40)
    affine = np.array(
        [
            [det_sign * 2.0, 0.0, 0.0, -det_sign * 40.0],
            [0.0, 2.0, 0.0, -40.0],
            [0.0, 0.0, 2.5, -50.0],
            [0.0, 0.0, 0.0, 1.0],
        ],
        dtype=float,
    )

    # Create synthetic CT NIfTI + skin body mask + liver mask with a tiny noise island
    ct_data = np.zeros(shape, dtype=np.float32)
    ct_nii = tmp_path / "ct.nii.gz"
    nib.save(nib.Nifti1Image(ct_data, affine), str(ct_nii))
    ct_meta = inspect_nifti_geometry(ct_nii)

    skin = np.zeros(shape, dtype=np.uint8)
    skin[4:36, 6:34, 4:36] = 1
    skin_raw = tmp_path / "body_trunc.nii.gz"
    skin_clean = tmp_path / "skin_clean.nii.gz"
    nib.save(nib.Nifti1Image(skin, affine), str(skin_raw))

    liver = np.zeros(shape, dtype=np.uint8)
    liver[8:22, 12:28, 12:28] = 1
    liver[2, 2, 2] = 1  # single-voxel island should be removed by clean_binary_mask
    liver_raw = tmp_path / "liver.nii.gz"
    liver_clean = tmp_path / "liver_clean.nii.gz"
    nib.save(nib.Nifti1Image(liver, affine), str(liver_raw))

    skin_info = clean_binary_mask("skin", skin_raw, skin_clean, keep_largest_only=True, fill_holes=True)
    liver_info = clean_binary_mask("liver", liver_raw, liver_clean, keep_largest_only=True, fill_holes=True)
    assert liver_info.raw_voxels == (14 * 16 * 16 + 1)
    assert liver_info.clean_voxels == (14 * 16 * 16)
    assert skin_info.is_empty is False

    skin_stats = mask_to_stl_ras("skin", skin_clean, tmp_path / "skin.stl", max_triangles=10_000)
    liver_stats = mask_to_stl_ras("liver", liver_clean, tmp_path / "liver.stl", max_triangles=10_000)

    assert liver_stats.volume_diff_pct < 10.0
    assert skin_stats.volume_diff_pct < 10.0

    report = validate_case_meshes(
        "LIVER_0001",
        ct_meta,
        {"skin": skin_stats, "liver": liver_stats},
        tmp_path / "validation.json",
    )
    assert report["passed"] is True
    assert report["structures"]["liver"]["is_closed"] is True
    assert report["structures"]["skin"]["is_closed"] is True

    lm = generate_landmarks_file("LIVER_0001", skin_clean, liver_clean, tmp_path / "landmarks.json")
    pts = lm["landmarks"]
    assert pts["rib_right"][0] > pts["rib_left"][0]
    assert pts["xiphoid"][2] > pts["umbilicus"][2]


def test_aggressive_decimation_respects_budget_and_stays_closed(tmp_path: Path) -> None:
    shape = (48, 48, 48)
    affine = np.eye(4, dtype=float)
    zz, yy, xx = np.ogrid[:48, :48, :48]
    sphere = (((xx - 24) ** 2 + (yy - 24) ** 2 + (zz - 24) ** 2) <= 16**2).astype(np.uint8)
    mask_path = tmp_path / "sphere.nii.gz"
    nib.save(nib.Nifti1Image(sphere, affine), str(mask_path))

    stats = mask_to_stl_ras("sphere", mask_path, tmp_path / "sphere.stl", max_triangles=400)
    assert stats.triangles <= 400
    assert stats.volume_diff_pct < 10.0

