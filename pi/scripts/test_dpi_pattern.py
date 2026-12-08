"""M2 Day-1 script: render a 640x360 fullscreen grid + crosshair test pattern.

Displays a passive alignment pattern on the active display (DPI or HDMI) to
verify resolution, aspect ratio, borderless fullscreen sizing, and orientation.
Does NOT modify GPIO pins, boot config, DPI overlays, or I2C registers.
"""

from __future__ import annotations

import argparse
import sys

import numpy as np


def build_test_pattern(width: int = 640, height: int = 360, grid_step: int = 40) -> np.ndarray:
    """Create a high-contrast 640x360 uint8 BGR alignment grid and crosshair image."""
    img = np.zeros((height, width, 3), dtype=np.uint8)

    # Subtle dark gray grid every grid_step pixels
    img[:, ::grid_step] = (60, 60, 60)
    img[::grid_step, :] = (60, 60, 60)

    # Outer 2 px white border to verify full active 640x360 bounds are visible (no overscan crop)
    img[0:2, :] = (255, 255, 255)
    img[-2:, :] = (255, 255, 255)
    img[:, 0:2] = (255, 255, 255)
    img[:, -2:] = (255, 255, 255)

    # Center crosshair in bright cyan (BGR)
    cx, cy = width // 2, height // 2
    img[max(0, cy - 1) : min(height, cy + 2), max(0, cx - 40) : min(width, cx + 41)] = (255, 255, 0)
    img[max(0, cy - 40) : min(height, cy + 41), max(0, cx - 1) : min(width, cx + 2)] = (255, 255, 0)

    # Top-left green marker and top-right red marker (BGR) to verify orientation / mirroring
    img[10:30, 10:30] = (0, 255, 0)
    img[10:30, width - 30 : width - 10] = (0, 0, 255)
    return img


def display_pattern(width: int = 640, height: int = 360, windowed: bool = False, seconds: int = 0) -> None:
    """Show the 640x360 pattern via OpenCV (or VTK fallback if cv2 is unavailable)."""
    pattern = build_test_pattern(width=width, height=height)
    try:
        import cv2  # type: ignore

        win_name = "DLP2000_640x360_Pattern"
        if windowed:
            cv2.namedWindow(win_name, cv2.WINDOW_NORMAL)
            cv2.resizeWindow(win_name, width, height)
        else:
            cv2.namedWindow(win_name, cv2.WINDOW_NORMAL)
            cv2.setWindowProperty(win_name, cv2.WND_PROP_FULLSCREEN, cv2.WINDOW_FULLSCREEN)

        # Draw text labels if cv2 is available
        labeled = pattern.copy()
        cv2.putText(labeled, f"{width}x{height} TEST", (20, height - 20), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 255, 255), 2)
        cv2.putText(labeled, "TL(G)", (36, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 255, 0), 1)
        cv2.putText(labeled, "TR(R)", (width - 88, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
        cv2.imshow(win_name, labeled)
        wait_ms = max(0, seconds * 1000)
        cv2.waitKey(wait_ms)
        cv2.destroyAllWindows()
        return
    except ImportError:
        pass

    # Pure VTK fallback (always available in vtk-env on Pi)
    import vtk
    from vtk.util.numpy_support import numpy_to_vtk

    rgb = pattern[:, :, ::-1].copy()  # BGR -> RGB, flip Y for VTK bottom-up image origin
    rgb = np.flipud(rgb)
    vtk_img = vtk.vtkImageData()
    vtk_img.SetDimensions(width, height, 1)
    arr = numpy_to_vtk(rgb.reshape(-1, 3), deep=True, array_type=vtk.VTK_UNSIGNED_CHAR)
    vtk_img.GetPointData().SetScalars(arr)

    viewer = vtk.vtkImageViewer2()
    viewer.SetInputData(vtk_img)
    rw = viewer.GetRenderWindow()
    rw.SetSize(width, height)
    if not windowed:
        rw.BordersOff()
        rw.FullScreenOn()
    viewer.Render()
    if seconds > 0:
        import time

        time.sleep(seconds)
    else:
        iren = vtk.vtkRenderWindowInteractor()
        viewer.SetupInteractor(iren)
        iren.Start()


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="M2 640x360 DPI/HDMI projector test pattern.")
    parser.add_argument("--width", type=int, default=640)
    parser.add_argument("--height", type=int, default=360)
    parser.add_argument("--windowed", action="store_true", help="Display in a bordered window.")
    parser.add_argument("--seconds", type=int, default=0, help="Auto-close after N seconds (0 = wait for key).")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    display_pattern(width=args.width, height=args.height, windowed=args.windowed, seconds=args.seconds)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
