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

### Raspberry Pi 4 Model B Rev 1.5 (`betic` @ `/home/betic`, 64-bit `aarch64`)
- Existing environment: `~/vtk-env` with **VTK 9.7.2** verified (do not reinstall VTK).
- Displays: `HDMI-A-2` (`1600×900`) and `DPI-1` (`640×360` at 55 Hz, 18-bit RGB666); software I²C on **bus 3** (`/dev/i2c-3`, GPIO 23 & 24).
```bash
source ~/vtk-env/bin/activate
# Install only missing Pi packages when approved (preserve VTK 9.7.2)
```

## Running Tests

```powershell
S:\Liver_Project\liver_env\Scripts\python.exe -m pytest
```
