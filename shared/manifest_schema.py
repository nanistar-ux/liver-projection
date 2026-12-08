"""Case package manifest dataclasses and strict contract validation.

Used by both the laptop packaging pipeline and the Raspberry Pi receiver
to enforce RAS-mm coordinates, SHA-256 integrity, approval gating, and
V1 structure status rules.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import hashlib
import json
from pathlib import Path
import re
from typing import Any

MANIFEST_VERSION = "1.0"
VALID_STATUSES = {"ok", "limited", "unavailable"}
ACTIVE_STATUSES = {"ok", "limited"}
SAFE_CASE_ID_RE = re.compile(r"^[A-Z][A-Z0-9]*_[0-9]{4,}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass
class PipelineInfo:
    """Metadata describing the laptop segmentation and meshing pipeline."""

    version: str
    totalsegmentator: str
    tasks: list[str]
    fast_mode: bool = False


@dataclass
class CoordinatesSpec:
    """Coordinate system specification; V1 requires RAS in millimetres."""

    frame: str = "RAS"
    units: str = "mm"


@dataclass
class SourceSeriesInfo:
    """Selected DICOM series metadata."""

    phase: str
    slice_thickness_mm: float
    selection_reason: str


@dataclass
class StructureEntry:
    """Single anatomical structure entry in the manifest."""

    name: str
    file: str | None
    status: str
    role: str | None = None
    render: bool | None = None
    color: list[float] | None = None
    opacity: float | None = None
    note: str | None = None
    sha256: str | None = None

    def to_dict(self) -> dict[str, Any]:
        """Serialize structure entry, omitting unset optional fields."""
        raw = asdict(self)
        return {k: v for k, v in raw.items() if v is not None or k in {"name", "file", "status"}}


@dataclass
class ApprovalInfo:
    """Human review approval block required before transfer or projection."""

    status: str
    reviewer: str = ""
    at: str = ""


@dataclass
class CaseManifest:
    """Top-level manifest.json contract between laptop and Raspberry Pi."""

    manifest_version: str
    case_id: str
    modality: str
    ct_source: str
    patient_specific: bool
    created_at: str
    pipeline: PipelineInfo
    coordinates: CoordinatesSpec
    source_series: SourceSeriesInfo
    structures: list[StructureEntry] = field(default_factory=list)
    landmarks_file: str = "landmarks.json"
    quality_file: str = "quality/validation.json"
    approval: ApprovalInfo = field(default_factory=lambda: ApprovalInfo(status="needs_review"))

    def to_dict(self) -> dict[str, Any]:
        """Convert manifest dataclass tree into a JSON-serializable dictionary."""
        return {
            "manifest_version": self.manifest_version,
            "case_id": self.case_id,
            "modality": self.modality,
            "ct_source": self.ct_source,
            "patient_specific": self.patient_specific,
            "created_at": self.created_at,
            "pipeline": asdict(self.pipeline),
            "coordinates": asdict(self.coordinates),
            "source_series": asdict(self.source_series),
            "structures": [s.to_dict() for s in self.structures],
            "landmarks_file": self.landmarks_file,
            "quality_file": self.quality_file,
            "approval": asdict(self.approval),
        }


def compute_sha256(file_path: Path) -> str:
    """Return lowercase hexadecimal SHA-256 digest for a file."""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _resolve_safe_relative_path(package_dir: Path, rel_path: str) -> Path | None:
    """Resolve rel_path strictly inside package_dir; return None if unsafe."""
    if not rel_path or Path(rel_path).is_absolute():
        return None
    root = package_dir.resolve()
    candidate = (root / rel_path).resolve()
    try:
        candidate.relative_to(root)
    except ValueError:
        return None
    return candidate


def _validate_relative_file(
    rel_path: Any,
    label: str,
    package_dir: Path | None,
    errors: list[str],
) -> Path | None:
    """Validate a required relative file reference and optionally check existence."""
    if not isinstance(rel_path, str) or not rel_path.strip():
        errors.append(f"{label} must be a non-empty relative path.")
        return None
    candidate_rel = Path(rel_path)
    if candidate_rel.is_absolute() or ".." in candidate_rel.parts:
        errors.append(f"{label} contains an unsafe path: {rel_path!r}")
        return None
    if package_dir is None:
        return None
    resolved = _resolve_safe_relative_path(package_dir, rel_path)
    if resolved is None or not resolved.is_file():
        errors.append(f"{label} file not found in package: {rel_path!r}")
        return None
    return resolved


def validate_manifest_dict(
    data: dict[str, Any],
    package_dir: Path | None = None,
    require_ready_flag: bool = False,
) -> tuple[bool, list[str]]:
    """Validate a parsed manifest dictionary against V1 contract rules.

    Args:
        data: Parsed JSON content of ``manifest.json``.
        package_dir: Optional case package directory to verify file presence
            and SHA-256 digests against.
        require_ready_flag: If True and ``package_dir`` is given, require
            ``ready.flag`` to exist in ``package_dir``.

    Returns:
        Tuple ``(is_valid, errors)`` where ``errors`` lists all violations.
    """
    errors: list[str] = []
    if not isinstance(data, dict):
        return False, ["Manifest root must be a JSON object."]

    if data.get("manifest_version") != MANIFEST_VERSION:
        errors.append(
            f"Unsupported manifest_version {data.get('manifest_version')!r}; expected {MANIFEST_VERSION!r}."
        )

    case_id = data.get("case_id")
    if not isinstance(case_id, str) or not SAFE_CASE_ID_RE.match(case_id):
        errors.append(f"Invalid anonymous case_id {case_id!r}; expected pattern like 'LIVER_0001'.")

    if data.get("modality") != "CT":
        errors.append(f"Unsupported modality {data.get('modality')!r}; V1 supports 'CT' only.")

    coords = data.get("coordinates")
    if not isinstance(coords, dict):
        errors.append("Missing or invalid 'coordinates' block.")
    else:
        if coords.get("frame") != "RAS":
            errors.append(f"Invalid coordinate frame {coords.get('frame')!r}; must be 'RAS'.")
        if coords.get("units") != "mm":
            errors.append(f"Invalid coordinate units {coords.get('units')!r}; must be 'mm'.")

    approval = data.get("approval")
    if not isinstance(approval, dict):
        errors.append("Missing or invalid 'approval' block.")
    else:
        if approval.get("status") != "approved":
            errors.append(
                f"Case is not approved (status={approval.get('status')!r}); only 'approved' cases are accepted."
            )
        if not isinstance(approval.get("reviewer"), str) or not approval["reviewer"].strip():
            errors.append("Approval 'reviewer' must be a non-empty string.")
        if not isinstance(approval.get("at"), str) or not approval["at"].strip():
            errors.append("Approval 'at' timestamp must be a non-empty string.")

    _validate_relative_file(data.get("landmarks_file"), "landmarks_file", package_dir, errors)
    _validate_relative_file(data.get("quality_file"), "quality_file", package_dir, errors)

    structures = data.get("structures")
    if not isinstance(structures, list) or not structures:
        errors.append("'structures' must be a non-empty list.")
    else:
        for idx, entry in enumerate(structures):
            if not isinstance(entry, dict):
                errors.append(f"structures[{idx}] must be an object.")
                continue
            name = entry.get("name", f"index_{idx}")
            status = entry.get("status")
            if status not in VALID_STATUSES:
                errors.append(f"Structure {name!r} has invalid status {status!r}.")
                continue
            if status == "unavailable":
                if entry.get("file") is not None:
                    errors.append(f"Unavailable structure {name!r} must have file=null.")
                continue

            # Active structure ("ok" or "limited") must have a file and valid SHA-256
            expected_sha = entry.get("sha256")
            if not isinstance(expected_sha, str) or not SHA256_RE.match(expected_sha.lower()):
                errors.append(f"Structure {name!r} missing valid 64-hex 'sha256'.")
                expected_sha = None

            resolved = _validate_relative_file(
                entry.get("file"), f"structures[{name}].file", package_dir, errors
            )
            if resolved is not None and expected_sha is not None:
                actual_sha = compute_sha256(resolved)
                if actual_sha != expected_sha.lower():
                    errors.append(
                        f"SHA-256 mismatch for {name!r}: expected {expected_sha.lower()}, got {actual_sha}."
                    )

    if package_dir is not None and require_ready_flag:
        if not (package_dir / "ready.flag").is_file():
            errors.append("Missing required 'ready.flag' in case package directory.")

    return len(errors) == 0, errors


def load_manifest_dict(manifest_path: Path) -> dict[str, Any]:
    """Load raw JSON dictionary from ``manifest.json``."""
    with manifest_path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def validate_manifest_file(
    manifest_path: Path,
    require_ready_flag: bool = False,
) -> tuple[bool, list[str]]:
    """Load and validate ``manifest.json`` relative to its parent package directory."""
    if not manifest_path.is_file():
        return False, [f"Manifest file not found: {manifest_path}"]
    try:
        data = load_manifest_dict(manifest_path)
    except (OSError, json.JSONDecodeError) as exc:
        return False, [f"Failed to parse manifest JSON: {exc}"]
    return validate_manifest_dict(
        data,
        package_dir=manifest_path.parent,
        require_ready_flag=require_ready_flag,
    )


def save_manifest(manifest: CaseManifest, output_path: Path) -> None:
    """Write a ``CaseManifest`` to JSON with consistent formatting."""
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as handle:
        json.dump(manifest.to_dict(), handle, indent=2)
        handle.write("\n")
