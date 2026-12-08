"""Rule-based CT series selection (portal venous preference, <=1.50 mm)."""

from __future__ import annotations

from dataclasses import dataclass
import logging
from pathlib import Path

from liverpipe.ingest import SeriesSummary

PREFERRED_THICKNESS_MM = 1.25
MAX_ACCEPTED_THICKNESS_MM = 1.50
MIN_VOLUMETRIC_SLICES = 30


@dataclass(frozen=True)
class SelectedSeries:
    """Chosen CT series and logged rationale."""

    series: SeriesSummary
    phase: str
    slice_thickness_mm: float
    selection_reason: str

    @property
    def series_dir(self) -> Path:
        return self.series.file_paths[0].parent


def _is_scout_or_localizer(series: SeriesSummary) -> bool:
    desc = series.series_description.lower()
    if any(tok in desc for tok in ("surview", "scout", "localizer", "topogram")):
        return True
    if any(tok in series.image_type for tok in ("LOCALIZER", "SURVIEW")):
        return True
    return series.slice_count < MIN_VOLUMETRIC_SLICES


def _infer_phase(series: SeriesSummary) -> str:
    desc = series.series_description.lower()
    if "portal" in desc or "pv" in desc:
        return "portal_venous"
    if "venous" in desc:
        return "venous"
    if "arterial" in desc or "art" in desc:
        return "arterial"
    if "delay" in desc or "equilib" in desc:
        return "delayed"
    if "plain" in desc or "non" in desc or "pre" in desc:
        return "non_contrast"
    return "contrast_unknown" if series.has_contrast_agent else "unknown"


def _score_series(series: SeriesSummary) -> tuple[int, float, int]:
    """Score series descending by clinical suitability for liver/vessel segmentation."""
    phase = _infer_phase(series)
    phase_rank = {
        "portal_venous": 50,
        "venous": 40,
        "arterial": 25,
        "delayed": 20,
        "contrast_unknown": 15,
        "unknown": 10,
        "non_contrast": 5,
    }[phase]

    thickness = series.slice_thickness_mm if series.slice_thickness_mm is not None else 99.0
    if thickness <= PREFERRED_THICKNESS_MM:
        thickness_rank = 20
    elif thickness <= MAX_ACCEPTED_THICKNESS_MM:
        thickness_rank = 15
    else:
        thickness_rank = 0

    return (phase_rank + thickness_rank, -thickness, series.slice_count)


def select_best_series(
    series_list: list[SeriesSummary],
    override: str | None = None,
    logger: logging.Logger | None = None,
) -> SelectedSeries:
    """Select the optimal CT series deterministically, or honour ``--series`` override.

    Args:
        series_list: Candidate CT ``SeriesSummary`` items.
        override: Optional match against ``series_number``, ``series_uid``, or
            case-insensitive substring of ``series_description``.
        logger: Optional logger to record selection rationale.
    """
    if not series_list:
        raise ValueError("Cannot select series from an empty list.")

    if override:
        needle = override.strip().lower()
        matches = [
            s
            for s in series_list
            if s.series_number.lower() == needle
            or s.series_uid.lower() == needle
            or needle in s.series_description.lower()
        ]
        if not matches:
            available = [f"{s.series_number}:{s.series_description}" for s in series_list]
            raise ValueError(f"Series override {override!r} matched none of: {available}")
        chosen = max(matches, key=_score_series)
        phase = _infer_phase(chosen)
        thickness = chosen.slice_thickness_mm or 0.0
        reason = (
            f"Manual override ({override!r}) matched {chosen.series_description!r} "
            f"(phase={phase}, thickness={thickness:.2f} mm, slices={chosen.slice_count})."
        )
        if logger:
            logger.info("Series selection: %s", reason)
        return SelectedSeries(chosen, phase, thickness, reason)

    volumetric = [s for s in series_list if not _is_scout_or_localizer(s)]
    pool = volumetric if volumetric else series_list

    chosen = max(pool, key=_score_series)
    phase = _infer_phase(chosen)
    thickness = chosen.slice_thickness_mm if chosen.slice_thickness_mm is not None else 0.0

    if thickness <= PREFERRED_THICKNESS_MM:
        thickness_note = f"<= {PREFERRED_THICKNESS_MM:.2f} mm preferred"
    elif thickness <= MAX_ACCEPTED_THICKNESS_MM:
        thickness_note = (
            f"accepted within <= {MAX_ACCEPTED_THICKNESS_MM:.2f} mm threshold "
            f"(no <= {PREFERRED_THICKNESS_MM:.2f} mm series available)"
        )
    else:
        thickness_note = f"fallback > {MAX_ACCEPTED_THICKNESS_MM:.2f} mm (thinnest matching series)"

    reason = (
        f"Selected {chosen.series_description or 'unnamed'!r} "
        f"(phase={phase}, thickness={thickness:.2f} mm [{thickness_note}], "
        f"slices={chosen.slice_count})."
    )
    if logger:
        logger.info("Series selection: %s", reason)
    return SelectedSeries(chosen, phase, thickness, reason)
