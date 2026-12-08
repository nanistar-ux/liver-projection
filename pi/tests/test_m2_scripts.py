"""Unit tests for M2 Day-1 Pi scripts (VTK render, DPI test pattern, camera probe)."""

from __future__ import annotations

from pathlib import Path
import sys

import numpy as np

from pi.scripts.test_camera import main as camera_main, probe_camera_environment
from pi.scripts.test_dpi_pattern import build_test_pattern
from pi.scripts.test_vtk_fullscreen import load_renderable_actors, run_vtk_fullscreen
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


def _create_mini_stl_package(tmp_path: Path) -> Path:
    """Create a tiny valid STL case package for VTK loading tests."""
    pkg = tmp_path / "LIVER_9999"
    (pkg / "meshes").mkdir(parents=True)
    (pkg / "quality").mkdir(parents=True)
    stl_path = pkg / "meshes" / "liver.stl"
    # Single valid ASCII STL triangle
    stl_path.write_text(
        "solid tri\n"
        "  facet normal 0 0 1\n"
        "    outer loop\n"
        "      vertex 0 0 0\n"
        "      vertex 10 0 0\n"
        "      vertex 0 10 0\n"
        "    endloop\n"
        "  endfacet\n"
        "endsolid tri\n",
        encoding="utf-8",
    )
    (pkg / "landmarks.json").write_text("{}", encoding="utf-8")
    (pkg / "quality" / "validation.json").write_text("{}", encoding="utf-8")
    (pkg / "ready.flag").write_text("ready\n", encoding="utf-8")

    manifest = CaseManifest(
        manifest_version="1.0",
        case_id="LIVER_9999",
        modality="CT",
        ct_source="public",
        patient_specific=False,
        created_at="2026-12-08T18:00:00+05:30",
        pipeline=PipelineInfo("0.1.0", "2.18.0", ["total"], False),
        coordinates=CoordinatesSpec("RAS", "mm"),
        source_series=SourceSeriesInfo("portal_venous", 1.5, "test"),
        structures=[
            StructureEntry(
                name="liver",
                file="meshes/liver.stl",
                role="display",
                render=True,
                color=[0.55, 0.27, 0.07],
                opacity=0.35,
                status="ok",
                sha256=compute_sha256(stl_path),
            )
        ],
        approval=ApprovalInfo("approved", "tester", "2026-12-08T18:00:00+05:30"),
    )
    save_manifest(manifest, pkg / "manifest.json")
    return pkg


def test_build_dpi_pattern_dimensions_and_markers() -> None:
    pattern = build_test_pattern(640, 360)
    assert pattern.shape == (360, 640, 3)
    assert pattern.dtype == np.uint8
    # Center crosshair should be bright cyan (B=255, G=255, R=0)
    assert tuple(int(x) for x in pattern[180, 320]) == (255, 255, 0)
    # Top-left green and top-right red markers
    assert tuple(int(x) for x in pattern[15, 15]) == (0, 255, 0)
    assert tuple(int(x) for x in pattern[15, 625]) == (0, 0, 255)


def test_camera_probe_reports_environment_without_crashing() -> None:
    info = probe_camera_environment()
    assert "python" in info
    assert isinstance(info["sdk_modules_missing"], list)
    assert camera_main(["--probe-only"]) == 0


def test_vtk_fullscreen_loads_and_renders_offscreen(tmp_path: Path) -> None:
    pkg = _create_mini_stl_package(tmp_path)
    actors, tris = load_renderable_actors(pkg, require_ready_flag=True)
    assert len(actors) == 1
    assert tris["liver"] == 1

    stats = run_vtk_fullscreen(
        pkg,
        width=640,
        height=360,
        fullscreen=False,
        offscreen=True,
        frames=3,
        require_ready_flag=True,
    )
    assert stats["actors"] == 1
    assert stats["total_triangles"] == 1
    assert stats["frames"] == 3
