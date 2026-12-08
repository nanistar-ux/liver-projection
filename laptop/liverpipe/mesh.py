"""Convert binary NIfTI masks to RAS-millimetre STL meshes using VTK only (no ITK)."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path

import nibabel as nib
import numpy as np
import vtk
from vtk.util.numpy_support import numpy_to_vtk


@dataclass(frozen=True)
class MeshBuildStats:
    """Geometry and volume metrics for a generated STL mesh in RAS mm."""

    name: str
    stl_path: Path
    triangles: int
    vertices: int
    mask_volume_mm3: float
    mesh_volume_mm3: float
    volume_diff_pct: float
    bounds_ras_mm: tuple[float, float, float, float, float, float]
    affine_det: float


DEFAULT_TRIANGLE_BUDGETS: dict[str, int] = {
    "skin": 20_000,
    "liver": 35_000,
    "liver_vessels": 15_000,
    "portal_splenic_vein": 10_000,
    "ivc": 10_000,
    "liver_tumor": 5_000,
}


def _build_vtk_image_from_mask(data: np.ndarray) -> vtk.vtkImageData:
    """Create vtkImageData in voxel index space (spacing=1, origin=0, Fortran order)."""
    nx, ny, nz = (int(d) for d in data.shape)
    img_data = vtk.vtkImageData()
    img_data.SetDimensions(nx, ny, nz)
    img_data.SetSpacing(1.0, 1.0, 1.0)
    img_data.SetOrigin(0.0, 0.0, 0.0)

    flat_f = np.asfortranarray(data, dtype=np.uint8).ravel(order="F")
    vtk_arr = numpy_to_vtk(flat_f, deep=True, array_type=vtk.VTK_UNSIGNED_CHAR)
    vtk_arr.SetName("mask")
    img_data.GetPointData().SetScalars(vtk_arr)
    return img_data


def _repair_non_manifold_and_fill(poly: vtk.vtkPolyData, max_iters: int = 5) -> vtk.vtkPolyData:
    """Remove triangles touching non-manifold pinch edges and seal small holes."""
    for _ in range(max_iters):
        nme = vtk.vtkFeatureEdges()
        nme.SetInputData(poly)
        nme.BoundaryEdgesOff()
        nme.FeatureEdgesOff()
        nme.ManifoldEdgesOff()
        nme.NonManifoldEdgesOn()
        nme.Update()
        nm_poly = nme.GetOutput()
        if nm_poly.GetNumberOfCells() == 0:
            break

        bad_pts: set[int] = set()
        locator = vtk.vtkPointLocator()
        locator.SetDataSet(poly)
        locator.BuildLocator()
        for idx in range(nm_poly.GetNumberOfPoints()):
            bad_pts.add(locator.FindClosestPoint(nm_poly.GetPoint(idx)))

        keep_ids = vtk.vtkIdTypeArray()
        pt_ids = vtk.vtkIdList()
        for cid in range(poly.GetNumberOfCells()):
            poly.GetCellPoints(cid, pt_ids)
            if not any(pt_ids.GetId(k) in bad_pts for k in range(pt_ids.GetNumberOfIds())):
                keep_ids.InsertNextValue(cid)

        sel = vtk.vtkSelectionNode()
        sel.SetFieldType(vtk.vtkSelectionNode.CELL)
        sel.SetContentType(vtk.vtkSelectionNode.INDICES)
        sel.SetSelectionList(keep_ids)
        sels = vtk.vtkSelection()
        sels.AddNode(sel)

        ext = vtk.vtkExtractSelection()
        ext.SetInputData(0, poly)
        ext.SetInputData(1, sels)
        ext.Update()

        geom = vtk.vtkGeometryFilter()
        geom.SetInputConnection(ext.GetOutputPort())
        geom.Update()

        fill = vtk.vtkFillHolesFilter()
        fill.SetInputConnection(geom.GetOutputPort())
        fill.SetHoleSize(1000.0)
        fill.Update()

        tri = vtk.vtkTriangleFilter()
        tri.SetInputConnection(fill.GetOutputPort())
        tri.Update()

        clean = vtk.vtkCleanPolyData()
        clean.SetInputConnection(tri.GetOutputPort())
        clean.Update()
        poly = clean.GetOutput()

    # Run a final hole fill + triangulation in case boundary edges exist without non-manifold edges.
    fill_final = vtk.vtkFillHolesFilter()
    fill_final.SetInputData(poly)
    fill_final.SetHoleSize(1000.0)
    fill_final.Update()

    tri_final = vtk.vtkTriangleFilter()
    tri_final.SetInputConnection(fill_final.GetOutputPort())
    tri_final.Update()

    clean_final = vtk.vtkCleanPolyData()
    clean_final.SetInputConnection(tri_final.GetOutputPort())
    clean_final.Update()
    return clean_final.GetOutput()


def _affine_to_vtk_matrix(affine: np.ndarray) -> vtk.vtkMatrix4x4:
    """Convert 4x4 numpy affine (voxel index -> RAS mm) into vtkMatrix4x4."""
    mat = vtk.vtkMatrix4x4()
    for r in range(4):
        for c in range(4):
            mat.SetElement(r, c, float(affine[r, c]))
    return mat


def mask_to_stl_ras(
    name: str,
    mask_path: Path,
    stl_path: Path,
    max_triangles: int | None = None,
    smooth_iterations: int = 15,
    pass_band: float = 0.1,
    logger: logging.Logger | None = None,
) -> MeshBuildStats:
    """Convert a binary NIfTI mask into a smoothed, decimated STL mesh in RAS mm.

    Follows section 10.1 strictly:
    1. Build vtkImageData in voxel index space (spacing 1, origin 0, Fortran order).
    2. Extract isosurface at 0.5 with vtkFlyingEdges3D.
    3. Transform vertices into RAS mm using the NIfTI 4x4 affine.
    4. Fix normals with vtkPolyDataNormals (AutoOrientNormals + Consistency) if det < 0.
    5. Smooth with vtkWindowedSincPolyDataFilter and decimate with vtkQuadricDecimation.
    6. Write binary STL and compute vtkMassProperties volume vs mask volume.
    """
    img = nib.load(str(mask_path))
    data = (img.get_fdata() > 0.5).astype(np.uint8)
    voxel_count = int(data.sum())
    if voxel_count == 0:
        raise ValueError(f"Mask {name!r} at {mask_path} is empty (0 foreground voxels).")

    affine = np.asarray(img.affine, dtype=float)
    det = float(np.linalg.det(affine[:3, :3]))
    voxel_vol_mm3 = abs(det)
    mask_volume_mm3 = float(voxel_count * voxel_vol_mm3)

    # Pad by 1 voxel on each border so boundary-touching masks (like body_trunc)
    # close cleanly on the image ends instead of leaving open caps.
    padded = np.pad(data, pad_width=1, mode="constant", constant_values=0)
    padded_affine = affine.copy()
    padded_affine[:3, 3] = affine[:3, 3] - affine[:3, :3] @ np.array([1.0, 1.0, 1.0])

    vtk_image = _build_vtk_image_from_mask(padded)

    flying = vtk.vtkFlyingEdges3D()
    flying.SetInputData(vtk_image)
    flying.SetValue(0, 0.5)
    flying.ComputeNormalsOff()
    flying.Update()

    # Transform from voxel index space -> RAS millimetres.
    transform = vtk.vtkTransform()
    transform.SetMatrix(_affine_to_vtk_matrix(padded_affine))
    tf_filter = vtk.vtkTransformPolyDataFilter()
    tf_filter.SetInputConnection(flying.GetOutputPort())
    tf_filter.SetTransform(transform)
    tf_filter.Update()

    poly = tf_filter.GetOutput()

    # Negative affine determinant reverses face winding; auto-orient normals outward.
    if det < 0:
        normals = vtk.vtkPolyDataNormals()
        normals.SetInputData(poly)
        normals.ConsistencyOn()
        normals.AutoOrientNormalsOn()
        normals.SplittingOff()
        normals.ComputePointNormalsOn()
        normals.ComputeCellNormalsOff()
        normals.Update()
        poly = normals.GetOutput()

    if smooth_iterations > 0 and poly.GetNumberOfCells() > 0:
        smoother = vtk.vtkWindowedSincPolyDataFilter()
        smoother.SetInputData(poly)
        smoother.SetNumberOfIterations(smooth_iterations)
        smoother.BoundarySmoothingOff()
        smoother.FeatureEdgeSmoothingOff()
        smoother.SetPassBand(pass_band)
        smoother.NonManifoldSmoothingOn()
        smoother.NormalizeCoordinatesOn()
        smoother.Update()
        poly = smoother.GetOutput()

    target_budget = max_triangles if max_triangles is not None else DEFAULT_TRIANGLE_BUDGETS.get(name, 20_000)
    if target_budget > 0:
        for pass_idx in range(4):
            current_tris = poly.GetNumberOfCells()
            if current_tris <= target_budget:
                break
            reduction = 1.0 - (float(target_budget) * 0.95 / float(current_tris))
            reduction = max(0.05, min(0.90, reduction))
            decimator = vtk.vtkQuadricDecimation()
            decimator.SetInputData(poly)
            decimator.SetTargetReduction(reduction)
            # First passes preserve volume; final pass allows looser reduction if still over budget.
            if pass_idx < 2:
                decimator.VolumePreservationOn()
            else:
                decimator.VolumePreservationOff()
            decimator.Update()
            poly = decimator.GetOutput()

    # Repair any non-manifold pinch edges or tiny holes introduced during decimation.
    repaired = _repair_non_manifold_and_fill(poly)

    normals_final = vtk.vtkPolyDataNormals()
    normals_final.SetInputData(repaired)
    normals_final.ConsistencyOn()
    normals_final.AutoOrientNormalsOn()
    normals_final.SplittingOff()
    normals_final.Update()
    final_poly = normals_final.GetOutput()

    stl_path.parent.mkdir(parents=True, exist_ok=True)
    writer = vtk.vtkSTLWriter()
    writer.SetFileName(str(stl_path))
    writer.SetInputData(final_poly)
    writer.SetFileTypeToBinary()
    if writer.Write() == 0:
        raise RuntimeError(f"vtkSTLWriter failed writing {stl_path}")

    mass = vtk.vtkMassProperties()
    mass.SetInputData(final_poly)
    mass.Update()
    mesh_vol_mm3 = float(mass.GetVolume())

    diff_pct = (
        abs(mesh_vol_mm3 - mask_volume_mm3) / mask_volume_mm3 * 100.0
        if mask_volume_mm3 > 0
        else 0.0
    )
    bounds = tuple(float(b) for b in final_poly.GetBounds())
    stats = MeshBuildStats(
        name=name,
        stl_path=stl_path,
        triangles=int(final_poly.GetNumberOfCells()),
        vertices=int(final_poly.GetNumberOfPoints()),
        mask_volume_mm3=mask_volume_mm3,
        mesh_volume_mm3=mesh_vol_mm3,
        volume_diff_pct=diff_pct,
        bounds_ras_mm=(bounds[0], bounds[1], bounds[2], bounds[3], bounds[4], bounds[5]),
        affine_det=det,
    )
    if logger:
        logger.info(
            "Mesh %-20s: tris=%d, mesh_vol=%.1f mL, mask_vol=%.1f mL, diff=%.2f%%",
            name,
            stats.triangles,
            mesh_vol_mm3 / 1000.0,
            mask_volume_mm3 / 1000.0,
            diff_pct,
        )
    return stats
