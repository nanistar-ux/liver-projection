"""M2 Day-1 script: inspect YDLIDAR OS30A SDK availability and grab depth/IR test frames.

Rule 10: No OS30A SDK function names, USB IDs, or intrinsics are invented here.
All SDK calls are marked with TODO(verify) until verified against the official
YDLIDAR OS30A SDK documentation installed on the target machine.
"""

from __future__ import annotations

import argparse
import importlib
from pathlib import Path
import platform
import shutil
import subprocess
import sys
from typing import Any


CANDIDATE_SDK_MODULES = (
    "ydlidar",
    "os30a",
    "pyos30a",
    "ydlidar_os30a",
    "ob_sdk",
)


def probe_camera_environment() -> dict[str, Any]:
    """Read-only probe of Python camera modules, OpenCV, and USB/video devices (no sudo)."""
    report: dict[str, Any] = {
        "platform": platform.platform(),
        "machine": platform.machine(),
        "python": platform.python_version(),
        "opencv_available": False,
        "opencv_version": None,
        "sdk_modules_found": [],
        "sdk_modules_missing": [],
        "video_devices": [],
        "lsusb_lines": [],
    }

    try:
        import cv2  # type: ignore

        report["opencv_available"] = True
        report["opencv_version"] = getattr(cv2, "__version__", "unknown")
    except ImportError:
        pass

    for mod_name in CANDIDATE_SDK_MODULES:
        try:
            importlib.import_module(mod_name)
            report["sdk_modules_found"].append(mod_name)
        except ImportError:
            report["sdk_modules_missing"].append(mod_name)

    if platform.system() == "Linux":
        dev_path = Path("/dev")
        report["video_devices"] = sorted(str(p) for p in dev_path.glob("video*"))
        lsusb_bin = shutil.which("lsusb")
        if lsusb_bin:
            proc = subprocess.run([lsusb_bin], capture_output=True, text=True, check=False)
            if proc.returncode == 0:
                report["lsusb_lines"] = [line.strip() for line in proc.stdout.splitlines() if line.strip()]

    return report


def capture_os30a_frames(output_dir: Path) -> None:
    """Capture depth + IR frames and save PNGs + PLY point cloud.

    TODO(verify): Replace this placeholder with the exact official YDLIDAR OS30A
    Python SDK initialization, stream listing (Depth, IR, RGB if any), camera
    intrinsics query (fx, fy, cx, cy), frame grab, and point-cloud export calls.
    """
    output_dir.mkdir(parents=True, exist_ok=True)
    raise NotImplementedError(
        "TODO(verify): YDLIDAR OS30A SDK bindings are not yet verified/installed. "
        "Check the official YDLIDAR OS30A SDK package (ARM64 vs x86_64) and fill in "
        "capture_os30a_frames()."
    )


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="M2 OS30A SDK probe and frame capture test.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path("camera_test_out"),
        help="Directory for test PNGs and PLY point cloud.",
    )
    parser.add_argument(
        "--probe-only",
        action="store_true",
        help="Only inspect SDK/OpenCV/device availability without opening the camera.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    info = probe_camera_environment()
    print("=== Camera / SDK Environment Probe ===")
    for k, v in info.items():
        print(f"{k}: {v}")

    if args.probe_only:
        return 0

    try:
        capture_os30a_frames(args.output_dir)
    except NotImplementedError as exc:
        print(f"\nMISSING SDK / NOT IMPLEMENTED: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
