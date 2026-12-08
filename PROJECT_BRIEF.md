# PROJECT BRIEF FOR GOOGLE ANTIGRAVITY
## Liver CT -> 3D Model -> Marker-Positioned Projection (College Research Project)

## 1. Project in one paragraph

A Windows laptop takes an abdominal **CT DICOM** scan, runs **TotalSegmentator** to segment the liver and supported vessels, converts the masks into **STL meshes in RAS millimetres**, and (after human approval) sends a **case package** to a **Raspberry Pi 4B**. The Pi detects **4 retroreflective skin markers** with a **YDLIDAR OS30A depth camera**, registers the CT model to those markers, renders the model with **VTK** from the exact point of view of a **TI DLP2000 EVM projector** (calibrated), and projects it onto a volunteer's abdomen. Version 1 uses a **public CT**, so the projection is an **illustrative overlay, not patient-specific anatomy**.

## 2. Context and constraints

| Item | Value |
|---|---|
| Purpose | College / research project demo |
| Deadline | Working volunteer demo in **1 week** (fast track, scripts OK), integrated apps within **1 month** |
| Owner's role | Automation + Pi side (rendering, depth camera, calibration, projection); the laptop pipeline must also exist to produce models |
| Laptop | Windows, NVIDIA RTX 2050 (**4 GB VRAM**), project root `S:\Liver_Project`, existing Python env `S:\Liver_Project\liver_env` |
| Pi | **Raspberry Pi 4 Model B** (not Pi 5), Raspberry Pi OS 64-bit |
| Depth camera | **YDLIDAR OS30A**: stereo IR structured light, 20-250 cm, accuracy error <1.5 cm, 1280x920, FOV 78 deg x 60 deg, USB 2.0, IR 830-850 nm. RGB stream: **unknown**. ARM64 SDK: **unknown** |
| Projector | **TI DLP LightCrafter Display 2000 EVM**, 640x360, DPI parallel RGB + I2C, designed for BeagleBone Black |
| Language | Python 3.10-3.11 on both machines |
| Rendering | VTK (required) |
| Not allowed as our dependency | ITK code written by us (TotalSegmentator's internal SimpleITK dependency is fine) |
| Modality | **CT only** in V1. MRI is future work |

## 3. Rules for the agent (follow strictly)

1. **Never modify original DICOM.** Work on copies only. Never commit DICOM, NIfTI, masks or any patient data to git (`.gitignore` them).
2. **No real identifiers anywhere** in code, logs, filenames or the DB. Use case codes like `LIVER_0001`.
3. **One coordinate convention: RAS, millimetres.** All meshes and landmarks are in RAS mm. Never silently flip axes. Any transform must be documented in code comments and in `manifest.json`.
4. **Do not resample before TotalSegmentator.** It resamples internally. Keep native geometry.
5. **Do not claim structures TotalSegmentator cannot produce.** Hepatic arteries, individual hepatic veins, separate SMV/splenic vein are `unavailable` in V1.
6. **Heavy AI runs only on the laptop.** The Pi never runs segmentation.
7. **No LLM agents, n8n or cloud services in the pipeline.** Plain deterministic Python only.
8. **Every step must be re-runnable** (idempotent) and log to a per-case log file.
9. **Prefer simple, readable code** (beginner-friendly), type hints, docstrings, small functions. No unnecessary frameworks.
10. **For hardware steps (DPI, I2C, camera SDK), do not invent pin numbers, register values or SDK function names.** Write the code with clearly marked `TODO(verify)` placeholders and tell me exactly what to check in the official TI / Raspberry Pi / YDLIDAR documentation.
11. **Every milestone ends with its acceptance checks run and reported.** If a check cannot run here (needs hardware), give me the exact command to run and what output to expect.
12. Ask before adding any dependency not listed in section 6.

## 4. System architecture

```
WINDOWS LAPTOP (heavy AI)                         RASPBERRY PI 4B (position + project)
-------------------------                         ------------------------------------
1  DICOM upload + validation (pydicom)            11 Receiver: ready.flag + SHA-256 check
2  Anonymisation (pydicom)                        12 OS30A: IR markers -> 3D points (mm)
3  Series selection (portal venous, <=1.25 mm)    13 Projector calibration (DLT, once per rig)
4  DICOM -> NIfTI (dcm2niix, NiBabel)             14 Registration CT landmarks -> markers
5  TotalSegmentator (total, liver_vessels, body)  15 VTK render from projector viewpoint
6  Mask cleaning (NumPy/SciPy)                    16 Fullscreen 640x360 -> DLP2000 (DPI)
7  Masks -> STL in RAS mm (VTK), decimated
8  Mesh validation (closed, fragments, volume)
9  Human review + approval (PySide6 + VTK)
10 Case package + SFTP transfer  --------------->  (only approved cases)
```

Only an **approved case package** crosses from laptop to Pi.

## 5. Version 1 structures

| Structure | Source | V1 status |
|---|---|---|
| Liver | TotalSegmentator `total` -> `liver` | available |
| Liver vessels (combined) | `liver_vessels` task -> `liver_vessels` | available, **combined label** |
| Portal + splenic vein (combined) | `total` -> `portal_vein_and_splenic_vein` | available, **combined label** |
| IVC | `total` -> `inferior_vena_cava` | available |
| Liver tumour | `liver_vessels` task -> `liver_tumor` | **candidate only, not a diagnosis** |
| Skin / body surface | `body` task (skin or body output) | used for registration and checks, not rendered |
| Hepatic artery, individual hepatic veins, SMV, separate splenic vein | -- | **unavailable** (future custom models) |

## 6. Technology stack

| Purpose | Library | Machine |
|---|---|---|
| DICOM read / anonymise | pydicom | Laptop |
| DICOM -> NIfTI | dcm2niix (CLI) | Laptop |
| NIfTI + affine | nibabel | Laptop |
| Arrays / mask cleaning | numpy, scipy | Both |
| Segmentation | TotalSegmentator (PyTorch CUDA) | Laptop |
| Meshing, validation, rendering | vtk | Both |
| GUI | PySide6 (+ VTK Qt interactor) | Laptop |
| DB | sqlite3 (stdlib) | Laptop |
| Transfer | paramiko (SFTP), hashlib | Laptop / Pi |
| Camera | YDLIDAR OS30A SDK | Pi (laptop fallback) |
| Marker detection, calibration | opencv-python | Pi |
| I2C | smbus2 | Pi |
| Service | systemd | Pi |

## 7. Repository layout

```
liver-projection/
├── PROJECT_BRIEF.md
├── README.md
├── .gitignore
├── shared/
│   └── manifest_schema.py
├── laptop/
│   ├── liverpipe/
│   │   ├── ingest.py  anonymize.py  select_series.py  convert.py
│   │   ├── segment.py masks.py  mesh.py  validate.py
│   │   ├── package.py transfer.py  landmarks.py
│   │   ├── db.py  jobs.py  config.py  logging_setup.py
│   │   └── cli.py
│   ├── gui/
│   ├── scripts/
│   └── tests/
├── pi/
│   ├── piproject/
│   │   ├── receiver.py  manifest.py  scene.py
│   │   ├── camera.py  markers.py  calibrate.py
│   │   ├── register.py  projector_view.py  app.py
│   ├── scripts/
│   ├── systemd/piproject.service
│   └── tests/
└── docs/
```

## 8. Case package and manifest (contract between laptop and Pi)

```
LIVER_0001/
├── manifest.json
├── landmarks.json
├── meshes/*.stl
├── quality/validation.json
└── ready.flag
```

The Pi must refuse a case if: `ready.flag` is missing, any checksum mismatches, `approval.status != "approved"`, or `coordinates` is not RAS/mm.

## 9. Case states (laptop SQLite)

`processing -> needs_review -> approved -> sent_to_pi -> loaded_for_projection`
plus `rejected` (reviewer) and `failed` (error). Only `approved` cases may be sent.

## 10. Key algorithms

- 10.1 Mask -> STL in RAS mm (VTK, no ITK)
- 10.2 Marker detection (Pi)
- 10.3 Projector calibration by DLT
- 10.4 Registration CT -> camera (Umeyama)
- 10.5 VTK camera = projector (world frame = OS30A camera frame)

## 11. Known hardware risks and fallbacks

- DLP2000 over DPI on Pi 4 -> HDMI projector fallback
- VTK OpenGL on Pi 4 -> `MESA_GL_VERSION_OVERRIDE=3.3` or fallback
- OS30A SDK on ARM64 -> run camera on laptop, send marker 3D points to Pi over TCP/JSON
- OS30A has no RGB -> retroreflective markers in IR image
- 4 GB VRAM -> `--fast` mode for testing; record in manifest

## 12. Preflight
Completed prior to M0. See `PREFLIGHT_REPORT.md` in workspace root.

## 13. Milestones
M0 (repo scaffold) -> M1 (Day 0 laptop pipeline) -> M2 (Day 1 Pi bring-up) -> M3 (marker detection) -> M4 (projector calibration) -> M5 (projector-matched VTK view) -> M6 (registration + full run) -> M7 (volunteer demo) -> W2-W4 (GUI, SFTP, systemd, validation).

## 14. Testing summary & 15. Claims & 16. Out of scope
- V1 is an illustrative overlay using a public CT, not patient-specific anatomy.
- No clinical/diagnostic claims; volunteer written consent required; beam kept away from eyes.
