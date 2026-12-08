"""Mesh geometry, closedness, volume, and RAS bounds validation."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

import vtk

from liverpipe.config import TOTAL_TRIANGLE_BUDGET
from liverpipe.convert import NiftiMetadata
from liverpipe.mesh import MeshBuildStats


def inspect_stl_topology(stl_path: Path) -> dict[str, Any]:
    """Read an STL and measure triangles, closedness, fragments, and volume."""
    reader = vtk.vtkSTLReader()
    reader.SetFileName(str(stl_path))
    reader.Update()
    poly = reader.GetOutput()

    edges = vtk.vtkFeatureEdges()
    edges.SetInputData(poly)
    edges.BoundaryEdgesOn()
    edges.FeatureEdgesOff()
    edges.ManifoldEdgesOff()
    edges.NonManifoldEdgesOff()
    edges.Update()
    boundary_edges = int(edges.GetOutput().GetNumberOfCells())

    conn = vtk.vtkPolyDataConnectivityFilter()
    conn.SetInputData(poly)
    conn.SetExtractionModeToAllRegions()
    conn.Update()
    fragments = int(conn.GetNumberOfExtractedRegions())

    mass = vtk.vtkMassProperties()
    mass.SetInputData(poly)
    mass.Update()

    bounds = tuple(float(b) for b in poly.GetBounds())
    return {
        "triangles": int(poly.GetNumberOfCells()),
        "vertices": int(poly.GetNumberOfPoints()),
        "boundary_edges": boundary_edges,
        "is_closed": boundary_edges == 0,
        "fragments": fragments,
        "mesh_volume_mm3": float(mass.GetVolume()),
        "bounds_ras_mm": list(bounds),
    }


def _bounds_within_ct(
    mesh_bounds: tuple[float, float, float, float, float, float],
    ct_meta: NiftiMetadata,
    tolerance_mm: float = 5.0,
) -> bool:
    """Return True if mesh RAS bounds lie within CT RAS bounds (+ smoothing tolerance)."""
    mins = ct_meta.ras_bounds_min_mm
    maxs = ct_meta.ras_bounds_max_mm
    return (
        mesh_bounds[0] >= mins[0] - tolerance_mm
        and mesh_bounds[1] <= maxs[0] + tolerance_mm
        and mesh_bounds[2] >= mins[1] - tolerance_mm
        and mesh_bounds[3] <= maxs[1] + tolerance_mm
        and mesh_bounds[4] >= mins[2] - tolerance_mm
        and mesh_bounds[5] <= maxs[2] + tolerance_mm
    )


def validate_case_meshes(
    case_id: str,
    ct_meta: NiftiMetadata,
    mesh_stats: dict[str, MeshBuildStats],
    output_path: Path,
    max_volume_diff_pct: float = 10.0,
    max_total_triangles: int = TOTAL_TRIANGLE_BUDGET,
    logger: logging.Logger | None = None,
) -> dict[str, Any]:
    """Validate all generated STL meshes and write ``quality/validation.json``."""
    structures_report: dict[str, Any] = {}
    total_triangles = 0
    all_passed = True
    failures: list[str] = []

    for name, stats in mesh_stats.items():
        topo = inspect_stl_topology(stats.stl_path)
        total_triangles += topo["triangles"]
        vol_ok = stats.volume_diff_pct <= max_volume_diff_pct
        bounds_ok = _bounds_within_ct(stats.bounds_ras_mm, ct_meta)
        closed_ok = bool(topo["is_closed"])

        if not vol_ok:
            all_passed = False
            failures.append(
                f"{name}: volume diff {stats.volume_diff_pct:.2f}% exceeds {max_volume_diff_pct:.1f}%"
            )
        if not bounds_ok:
            all_passed = False
            failures.append(f"{name}: RAS bounds outside CT bounds")
        if not closed_ok:
            all_passed = False
            failures.append(f"{name}: mesh not closed (boundary_edges={topo['boundary_edges']})")

        structures_report[name] = {
            "stl_file": stats.stl_path.name,
            "triangles": topo["triangles"],
            "vertices": topo["vertices"],
            "mask_volume_mm3": round(stats.mask_volume_mm3, 2),
            "mesh_volume_mm3": round(topo["mesh_volume_mm3"], 2),
            "volume_diff_pct": round(stats.volume_diff_pct, 3),
            "volume_within_10pct": vol_ok,
            "is_closed": closed_ok,
            "boundary_edges": topo["boundary_edges"],
            "fragments": topo["fragments"],
            "bounds_ras_mm": [round(b, 2) for b in stats.bounds_ras_mm],
            "bounds_within_ct": bounds_ok,
        }

    budget_ok = total_triangles <= max_total_triangles
    if not budget_ok:
        all_passed = False
        failures.append(f"total triangles {total_triangles} exceeds budget {max_total_triangles}")

    report = {
        "case_id": case_id,
        "coordinates": {"frame": "RAS", "units": "mm"},
        "ct_ras_bounds_min_mm": [round(x, 2) for x in ct_meta.ras_bounds_min_mm],
        "ct_ras_bounds_max_mm": [round(x, 2) for x in ct_meta.ras_bounds_max_mm],
        "total_triangles": total_triangles,
        "triangle_budget": max_total_triangles,
        "triangle_budget_ok": budget_ok,
        "passed": all_passed,
        "failures": failures,
        "structures": structures_report,
    }

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(report, handle, indent=2)
        handle.write("\n")

    if logger:
        logger.info(
            "Validation %s: passed=%s, total_triangles=%d/%d, failures=%s",
            case_id,
            all_passed,
            total_triangles,
            max_total_triangles,
            failures or "none",
        )
    return report
