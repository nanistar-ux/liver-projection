# Liver CT → 3D Model → Marker-Positioned Projection

College research project (Version 1): automated Windows laptop pipeline that segments abdominal CT DICOM scans into RAS-millimetre STL meshes using TotalSegmentator and VTK, paired with a Raspberry Pi 4B projection runtime that detects retroreflective abdominal skin markers (YDLIDAR OS30A) and projects a viewpoint-matched 3D overlay (TI DLP2000 EVM).

> **V1 Scope Notice:** Version 1 uses a **public CT**, so the projection is an **illustrative overlay, not patient-specific anatomy**, and is not intended for clinical, diagnostic, or surgical use.

## Repository Layout

- `shared/` — Case package manifest schema & validation shared between laptop and Pi (`manifest_schema.py`).
- `laptop/` — Heavy AI segmentation, DICOM anonymisation, meshing, validation, GUI (Week 2), and Week-1 CLI scripts (`liverpipe/`, `gui/`, `scripts/`, `tests/`).
- `pi/` — Raspberry Pi 4B receiver, OS30A marker detection, DLT projector calibration, Umeyama registration, VTK projector-matched rendering, and systemd service (`piproject/`, `scripts/`, `systemd/`, `tests/`).
- `docs/` — Hardware bring-up and setup documentation (DLP2000 DPI/I2C, OS30A SDK).

## Setup

### Laptop (Windows, Python 3.11)
```powershell
# Using the existing project environment:
S:\Liver_Project\liver_env\Scripts\python.exe -m pip install -r requirements-laptop.txt
```

### Raspberry Pi 4B (Raspberry Pi OS 64-bit, Python 3.10–3.11)
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements-pi.txt
```

## Running Tests

```powershell
S:\Liver_Project\liver_env\Scripts\python.exe -m pytest
```
