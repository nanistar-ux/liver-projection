"""Unit tests for shared.manifest_schema contract validation."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from shared.manifest_schema import (
    ApprovalInfo,
    CaseManifest,
    CoordinatesSpec,
    PipelineInfo,
    SourceSeriesInfo,
    StructureEntry,
    compute_sha256,
    save_manifest,
    validate_manifest_dict,
    validate_manifest_file,
)


def _build_valid_package(tmp_path: Path) -> tuple[Path, dict]:
    """Create a minimal valid case package directory and return (pkg_dir, manifest_dict)."""
    pkg = tmp_path / "LIVER_0001"
    meshes = pkg / "meshes"
    quality = pkg / "quality"
    meshes.mkdir(parents=True)
    quality.mkdir(parents=True)

    liver_stl = meshes / "liver.stl"
    liver_stl.write_bytes(b"solid liver\nendsolid liver\n")
    (pkg / "landmarks.json").write_text('{"case_id": "LIVER_0001"}', encoding="utf-8")
    (quality / "validation.json").write_text('{"passed": true}', encoding="utf-8")
    (pkg / "ready.flag").write_text("ready\n", encoding="utf-8")

    manifest = CaseManifest(
        manifest_version="1.0",
        case_id="LIVER_0001",
        modality="CT",
        ct_source="public",
        patient_specific=False,
        created_at="2026-12-08T17:30:00+05:30",
        pipeline=PipelineInfo(
            version="0.1.0",
            totalsegmentator="2.18.0",
            tasks=["total", "liver_vessels", "body"],
            fast_mode=False,
        ),
        coordinates=CoordinatesSpec(frame="RAS", units="mm"),
        source_series=SourceSeriesInfo(
            phase="portal_venous",
            slice_thickness_mm=1.5,
            selection_reason="Portal THIN contrast series",
        ),
        structures=[
            StructureEntry(
                name="liver",
                file="meshes/liver.stl",
                role="display",
                render=True,
                color=[0.55, 0.27, 0.07],
                opacity=0.35,
                status="ok",
                sha256=compute_sha256(liver_stl),
            ),
            StructureEntry(
                name="hepatic_artery",
                file=None,
                status="unavailable",
                note="future custom model",
            ),
        ],
        landmarks_file="landmarks.json",
        quality_file="quality/validation.json",
        approval=ApprovalInfo(status="approved", reviewer="reviewer_1", at="2026-12-08T17:35:00+05:30"),
    )
    manifest_path = pkg / "manifest.json"
    save_manifest(manifest, manifest_path)
    return pkg, manifest.to_dict()


def test_valid_manifest_passes(tmp_path: Path) -> None:
    pkg, _ = _build_valid_package(tmp_path)
    ok, errors = validate_manifest_file(pkg / "manifest.json", require_ready_flag=True)
    assert ok is True
    assert errors == []


def test_rejects_missing_checksum(tmp_path: Path) -> None:
    pkg, data = _build_valid_package(tmp_path)
    bad = copy.deepcopy(data)
    del bad["structures"][0]["sha256"]
    ok, errors = validate_manifest_dict(bad, package_dir=pkg)
    assert ok is False
    assert any("sha256" in err for err in errors)


def test_rejects_checksum_mismatch(tmp_path: Path) -> None:
    pkg, _ = _build_valid_package(tmp_path)
    (pkg / "meshes" / "liver.stl").write_bytes(b"corrupted stl bytes")
    ok, errors = validate_manifest_file(pkg / "manifest.json")
    assert ok is False
    assert any("SHA-256 mismatch" in err for err in errors)


def test_rejects_non_approved_status(tmp_path: Path) -> None:
    pkg, data = _build_valid_package(tmp_path)
    for status in ("needs_review", "rejected", "processing"):
        bad = copy.deepcopy(data)
        bad["approval"]["status"] = status
        ok, errors = validate_manifest_dict(bad, package_dir=pkg)
        assert ok is False
        assert any("approved" in err for err in errors)


def test_rejects_non_ras_or_non_mm(tmp_path: Path) -> None:
    pkg, data = _build_valid_package(tmp_path)
    bad_frame = copy.deepcopy(data)
    bad_frame["coordinates"]["frame"] = "LPS"
    ok, errors = validate_manifest_dict(bad_frame, package_dir=pkg)
    assert ok is False
    assert any("RAS" in err for err in errors)

    bad_units = copy.deepcopy(data)
    bad_units["coordinates"]["units"] = "cm"
    ok, errors = validate_manifest_dict(bad_units, package_dir=pkg)
    assert ok is False
    assert any("mm" in err for err in errors)


def test_rejects_missing_ready_flag(tmp_path: Path) -> None:
    pkg, _ = _build_valid_package(tmp_path)
    (pkg / "ready.flag").unlink()
    ok, errors = validate_manifest_file(pkg / "manifest.json", require_ready_flag=True)
    assert ok is False
    assert any("ready.flag" in err for err in errors)


def test_rejects_path_traversal_and_non_ct(tmp_path: Path) -> None:
    pkg, data = _build_valid_package(tmp_path)
    bad = copy.deepcopy(data)
    bad["modality"] = "MRI"
    bad["structures"][0]["file"] = "../outside.stl"
    ok, errors = validate_manifest_dict(bad, package_dir=pkg)
    assert ok is False
    assert any("CT" in err for err in errors)
    assert any("unsafe path" in err for err in errors)


def test_rejects_unavailable_with_file(tmp_path: Path) -> None:
    pkg, data = _build_valid_package(tmp_path)
    bad = copy.deepcopy(data)
    bad["structures"][1]["file"] = "meshes/hepatic_artery.stl"
    ok, errors = validate_manifest_dict(bad, package_dir=pkg)
    assert ok is False
    assert any("file=null" in err for err in errors)


def test_invalid_json_manifest_file(tmp_path: Path) -> None:
    bad_file = tmp_path / "manifest.json"
    bad_file.write_text("{not valid json", encoding="utf-8")
    ok, errors = validate_manifest_file(bad_file)
    assert ok is False
    assert any("parse manifest JSON" in err for err in errors)
