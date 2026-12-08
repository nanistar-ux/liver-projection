"""Assemble a self-contained case package folder with manifest and SHA-256 hashes."""

from __future__ import annotations

from datetime import datetime
import logging
from pathlib import Path
import shutil

from liverpipe.config import COORDINATE_FRAME, COORDINATE_UNITS, PIPELINE_VERSION, V1_STRUCTURES
from liverpipe.mesh import MeshBuildStats
from liverpipe.segment import get_totalsegmentator_version
from liverpipe.select_series import SelectedSeries
from shared.manifest_schema import (
    ApprovalInfo,
    CaseManifest,
    CoordinatesSpec,
    MANIFEST_VERSION,
    PipelineInfo,
    SourceSeriesInfo,
    StructureEntry,
    compute_sha256,
    save_manifest,
)


def build_case_package(
    case_id: str,
    package_dir: Path,
    selected_series: SelectedSeries,
    mesh_stats: dict[str, MeshBuildStats],
    landmarks_path: Path,
    validation_path: Path,
    fast_mode: bool = False,
    ct_source: str = "public",
    patient_specific: bool = False,
    approve_reviewer: str | None = None,
    write_ready_flag: bool = False,
    logger: logging.Logger | None = None,
) -> Path:
    """Create ``package_dir`` containing meshes, landmarks, validation, and manifest.json."""
    if package_dir.exists():
        shutil.rmtree(package_dir)
    meshes_dir = package_dir / "meshes"
    quality_dir = package_dir / "quality"
    meshes_dir.mkdir(parents=True, exist_ok=True)
    quality_dir.mkdir(parents=True, exist_ok=True)

    shutil.copy2(landmarks_path, package_dir / "landmarks.json")
    shutil.copy2(validation_path, quality_dir / "validation.json")

    entries: list[StructureEntry] = []
    for spec in V1_STRUCTURES:
        stats = mesh_stats.get(spec.name)
        if spec.default_status == "unavailable" or stats is None:
            note = spec.note or ("not detected in scan" if spec.task else "future custom model")
            entries.append(
                StructureEntry(
                    name=spec.name,
                    file=None,
                    role=spec.role if spec.task is None else spec.role,
                    render=False if spec.task else None,
                    status="unavailable",
                    note=note,
                )
            )
            continue

        rel_stl = f"meshes/{spec.name}.stl"
        dst_stl = package_dir / rel_stl
        shutil.copy2(stats.stl_path, dst_stl)
        entries.append(
            StructureEntry(
                name=spec.name,
                file=rel_stl,
                role=spec.role,
                render=spec.render,
                color=list(spec.color),
                opacity=spec.opacity,
                status=spec.default_status,
                note=spec.note,
                sha256=compute_sha256(dst_stl),
            )
        )

    now_iso = datetime.now().astimezone().isoformat(timespec="seconds")
    if approve_reviewer:
        approval = ApprovalInfo(status="approved", reviewer=approve_reviewer, at=now_iso)
    else:
        approval = ApprovalInfo(status="needs_review", reviewer="", at="")

    manifest = CaseManifest(
        manifest_version=MANIFEST_VERSION,
        case_id=case_id,
        modality="CT",
        ct_source=ct_source,
        patient_specific=patient_specific,
        created_at=now_iso,
        pipeline=PipelineInfo(
            version=PIPELINE_VERSION,
            totalsegmentator=get_totalsegmentator_version(),
            tasks=["total", "liver_vessels", "body"],
            fast_mode=fast_mode,
        ),
        coordinates=CoordinatesSpec(frame=COORDINATE_FRAME, units=COORDINATE_UNITS),
        source_series=SourceSeriesInfo(
            phase=selected_series.phase,
            slice_thickness_mm=round(selected_series.slice_thickness_mm, 3),
            selection_reason=selected_series.selection_reason,
        ),
        structures=entries,
        landmarks_file="landmarks.json",
        quality_file="quality/validation.json",
        approval=approval,
    )

    manifest_path = package_dir / "manifest.json"
    save_manifest(manifest, manifest_path)

    if write_ready_flag:
        if approval.status != "approved":
            raise ValueError("Cannot write ready.flag for a non-approved case package.")
        (package_dir / "ready.flag").write_text(f"{case_id}\n", encoding="utf-8")

    if logger:
        logger.info(
            "Packaged %s -> %s (approval=%s, active_meshes=%d)",
            case_id,
            package_dir,
            approval.status,
            sum(1 for e in entries if e.status != "unavailable"),
        )
    return manifest_path
