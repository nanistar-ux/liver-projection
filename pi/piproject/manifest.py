"""Pi-side case manifest validation wrapper using shared.manifest_schema."""

from __future__ import annotations

from pathlib import Path

from shared.manifest_schema import validate_manifest_file


def verify_case_package(case_dir: Path) -> tuple[bool, list[str]]:
    """Verify an incoming or loaded case package on the Raspberry Pi.

    Requires ``ready.flag``, ``approval.status == 'approved'``, RAS/mm
    coordinates, and valid SHA-256 checksums for all active structures.
    """
    return validate_manifest_file(case_dir / "manifest.json", require_ready_flag=True)
