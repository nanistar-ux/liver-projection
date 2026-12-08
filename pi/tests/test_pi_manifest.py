"""Pi-side contract tests for verifying incoming case packages."""

from __future__ import annotations

from pathlib import Path

from piproject.manifest import verify_case_package
from shared.manifest_schema import (
    ApprovalInfo,
    CaseManifest,
    CoordinatesSpec,
    PipelineInfo,
    SourceSeriesInfo,
    StructureEntry,
    compute_sha256,
    save_manifest,
)


def test_pi_verify_case_package_requires_ready_flag_and_checksum(tmp_path: Path) -> None:
    case_dir = tmp_path / "LIVER_0002"
    (case_dir / "meshes").mkdir(parents=True)
    (case_dir / "quality").mkdir(parents=True)
    stl = case_dir / "meshes" / "liver.stl"
    stl.write_bytes(b"solid test\nendsolid test\n")
    (case_dir / "landmarks.json").write_text("{}", encoding="utf-8")
    (case_dir / "quality" / "validation.json").write_text("{}", encoding="utf-8")

    manifest = CaseManifest(
        manifest_version="1.0",
        case_id="LIVER_0002",
        modality="CT",
        ct_source="public",
        patient_specific=False,
        created_at="2026-12-08T17:30:00+05:30",
        pipeline=PipelineInfo("0.1.0", "2.18.0", ["total"], False),
        coordinates=CoordinatesSpec("RAS", "mm"),
        source_series=SourceSeriesInfo("portal_venous", 1.5, "test"),
        structures=[
            StructureEntry(
                name="liver",
                file="meshes/liver.stl",
                status="ok",
                sha256=compute_sha256(stl),
            )
        ],
        approval=ApprovalInfo("approved", "tester", "2026-12-08T17:35:00+05:30"),
    )
    save_manifest(manifest, case_dir / "manifest.json")

    ok_no_flag, errors_no_flag = verify_case_package(case_dir)
    assert ok_no_flag is False
    assert any("ready.flag" in err for err in errors_no_flag)

    (case_dir / "ready.flag").write_text("ready\n", encoding="utf-8")
    ok_with_flag, errors_with_flag = verify_case_package(case_dir)
    assert ok_with_flag is True
    assert errors_with_flag == []
