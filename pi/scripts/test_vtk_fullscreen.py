"""M2 Day-1 script: render an approved case package STL set in VTK at 640x360.

Designed for Raspberry Pi 4B (640x360 DLP2000 / HDMI display) and also usable
on the laptop for bench verification. Never modifies any STL or manifest files.
"""

from __future__ import annotations

import argparse
from pathlib import Path
import sys
import time

import vtk

_REPO_ROOT = Path(__file__).resolve().parents[2]
_PI_ROOT = Path(__file__).resolve().parents[1]
for _p in (str(_REPO_ROOT), str(_PI_ROOT)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from shared.manifest_schema import load_manifest_dict, validate_manifest_dict


def load_renderable_actors(
    package_dir: Path,
    require_ready_flag: bool = True,
) -> tuple[list[vtk.vtkActor], dict[str, int]]:
    """Validate package manifest and build flat-colored VTK actors for display structures."""
    manifest_path = package_dir / "manifest.json"
    data = load_manifest_dict(manifest_path)
    ok, errors = validate_manifest_dict(
        data,
        package_dir=package_dir,
        require_ready_flag=require_ready_flag,
    )
    if not ok:
        raise ValueError(f"Case package validation failed: {errors}")

    actors: list[vtk.vtkActor] = []
    tri_counts: dict[str, int] = {}

    for entry in data["structures"]:
        if entry.get("status") not in ("ok", "limited"):
            continue
        if not entry.get("render", False):
            continue
        rel_file = entry.get("file")
        if not rel_file:
            continue
        stl_path = package_dir / rel_file

        reader = vtk.vtkSTLReader()
        reader.SetFileName(str(stl_path))
        reader.Update()
        poly = reader.GetOutput()
        tri_counts[entry["name"]] = int(poly.GetNumberOfCells())

        mapper = vtk.vtkPolyDataMapper()
        mapper.SetInputConnection(reader.GetOutputPort())

        actor = vtk.vtkActor()
        actor.SetMapper(mapper)

        color = entry.get("color", [1.0, 1.0, 1.0])
        opacity = float(entry.get("opacity", 1.0))
        prop = actor.GetProperty()
        prop.SetColor(float(color[0]), float(color[1]), float(color[2]))
        prop.SetOpacity(opacity)
        # Bright flat colors per section 10.5 (no lighting tricks for projector output).
        prop.LightingOff()
        actors.append(actor)

    if not actors:
        raise ValueError(f"No renderable structures found in {package_dir}")
    return actors, tri_counts


def run_vtk_fullscreen(
    package_dir: Path,
    width: int = 640,
    height: int = 360,
    fullscreen: bool = True,
    offscreen: bool = False,
    frames: int = 60,
    require_ready_flag: bool = False,
) -> dict[str, float | int | str]:
    """Render the case STLs at 640x360 and report render time and FPS."""
    actors, tri_counts = load_renderable_actors(
        package_dir,
        require_ready_flag=require_ready_flag,
    )

    renderer = vtk.vtkRenderer()
    renderer.SetBackground(0.0, 0.0, 0.0)
    for actor in actors:
        renderer.AddActor(actor)
    renderer.ResetCamera()

    window = vtk.vtkRenderWindow()
    window.AddRenderer(renderer)
    window.SetSize(width, height)
    window.SetWindowName("Liver Projection - VTK 640x360 Test")
    if offscreen:
        window.SetOffScreenRendering(1)
    elif fullscreen:
        window.BordersOff()
        window.FullScreenOn()

    window.Render()
    capabilities = window.ReportCapabilities() or ""
    gl_lines = [
        line.strip()
        for line in capabilities.splitlines()
        if any(k in line for k in ("OpenGL vendor", "OpenGL renderer", "OpenGL version"))
    ]

    cam = renderer.GetActiveCamera()
    t0 = time.perf_counter()
    for _ in range(frames):
        cam.Azimuth(360.0 / max(frames, 1))
        window.Render()
    elapsed = time.perf_counter() - t0
    fps = float(frames) / max(elapsed, 1e-6)
    ms_per_frame = (elapsed / max(frames, 1)) * 1000.0

    stats: dict[str, float | int | str] = {
        "vtk_version": vtk.vtkVersion.GetVTKVersion(),
        "actors": len(actors),
        "total_triangles": sum(tri_counts.values()),
        "frames": frames,
        "elapsed_s": round(elapsed, 3),
        "ms_per_frame": round(ms_per_frame, 2),
        "fps": round(fps, 2),
        "gl_info": " | ".join(gl_lines) if gl_lines else "unavailable",
    }
    return stats


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="M2 VTK 640x360 fullscreen render test.")
    parser.add_argument("package_dir", type=Path, help="Approved case package directory (e.g. LIVER_0001).")
    parser.add_argument("--width", type=int, default=640, help="Window width (default 640).")
    parser.add_argument("--height", type=int, default=360, help="Window height (default 360).")
    parser.add_argument("--windowed", action="store_true", help="Run bordered windowed instead of fullscreen.")
    parser.add_argument("--offscreen", action="store_true", help="Run offscreen (for headless/CI checks).")
    parser.add_argument("--frames", type=int, default=60, help="Number of frames to benchmark.")
    parser.add_argument(
        "--require-ready-flag",
        action="store_true",
        help="Enforce ready.flag presence (always true in production receiver).",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    stats = run_vtk_fullscreen(
        package_dir=args.package_dir,
        width=args.width,
        height=args.height,
        fullscreen=not args.windowed,
        offscreen=args.offscreen,
        frames=args.frames,
        require_ready_flag=args.require_ready_flag,
    )
    for key, value in stats.items():
        print(f"{key}: {value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
