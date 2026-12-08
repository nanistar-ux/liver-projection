"""Configuration defaults and V1 structure definitions for laptop pipeline."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

DEFAULT_RUNTIME_ROOT = Path(r"S:\Liver_Project")
DEFAULT_ORIGINAL_DIR = DEFAULT_RUNTIME_ROOT / "data" / "original"
DEFAULT_CASES_DIR = DEFAULT_RUNTIME_ROOT / "data" / "cases"
DEFAULT_DB_PATH = DEFAULT_RUNTIME_ROOT / "db" / "liver.sqlite"

PIPELINE_VERSION = "0.1.0"
COORDINATE_FRAME = "RAS"
COORDINATE_UNITS = "mm"
TOTAL_TRIANGLE_BUDGET = 100_000


@dataclass(frozen=True)
class StructureSpec:
    """Static definition of a V1 anatomical structure."""

    name: str
    task: str | None
    mask_filename: str | None
    role: str
    render: bool
    color: tuple[float, float, float]
    opacity: float
    default_status: str
    note: str | None = None


V1_STRUCTURES: tuple[StructureSpec, ...] = (
    StructureSpec(
        name="skin",
        task="body",
        mask_filename="body_trunc.nii.gz",
        role="registration",
        render=False,
        color=(0.9, 0.9, 0.9),
        opacity=0.0,
        default_status="ok",
    ),
    StructureSpec(
        name="liver",
        task="total",
        mask_filename="liver.nii.gz",
        role="display",
        render=True,
        color=(0.55, 0.27, 0.07),
        opacity=0.35,
        default_status="ok",
    ),
    StructureSpec(
        name="liver_vessels",
        task="liver_vessels",
        mask_filename="liver_vessels.nii.gz",
        role="display",
        render=True,
        color=(0.2, 0.4, 1.0),
        opacity=1.0,
        default_status="ok",
        note="combined label",
    ),
    StructureSpec(
        name="portal_splenic_vein",
        task="total",
        mask_filename="portal_vein_and_splenic_vein.nii.gz",
        role="display",
        render=True,
        color=(0.6, 0.2, 0.9),
        opacity=1.0,
        default_status="ok",
        note="combined label",
    ),
    StructureSpec(
        name="ivc",
        task="total",
        mask_filename="inferior_vena_cava.nii.gz",
        role="display",
        render=True,
        color=(0.0, 0.8, 1.0),
        opacity=1.0,
        default_status="ok",
    ),
    StructureSpec(
        name="liver_tumor",
        task="liver_vessels",
        mask_filename="liver_tumor.nii.gz",
        role="display",
        render=True,
        color=(1.0, 0.9, 0.0),
        opacity=1.0,
        default_status="limited",
        note="candidate only",
    ),
    StructureSpec(
        name="hepatic_artery",
        task=None,
        mask_filename=None,
        role="display",
        render=False,
        color=(1.0, 0.2, 0.2),
        opacity=1.0,
        default_status="unavailable",
        note="future custom model",
    ),
)
