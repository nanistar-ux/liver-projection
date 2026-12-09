# TI DLP2000 EVM on Raspberry Pi 4 Model B (Rev 1.5) — Day 1 Bring-Up Guide

> **Safety & Integrity Rule:** Do **not** change existing GPIO jumper wiring, boot config (`/boot/firmware/config.txt` or `/boot/config.txt`), DPI overlays, or I²C registers without verifying every pin, polarity, timing parameter, and register address against the official **TI DLPDLCR2000EVM User's Guide (DLPU049)** and **Raspberry Pi DPI documentation**.

---

## 1. Current Hardware Context
- **Host SBC:** Raspberry Pi 4 Model B Rev 1.5 (`aarch64`, Debian-based Raspberry Pi OS, kernel `6.18.50+rpt-rpi-v8`)
- **User / Home / Env:** `betic` (`/home/betic`), existing Python venv `~/vtk-env` (`VTK 9.7.2` verified — do not reinstall VTK)
- **Displays detected:** `HDMI-A-2` (`1600×900`) and `DPI-1` (`640×360` at 55 Hz; 18-bit RGB666 DPI overlay configured in `config.txt`)
- **I²C interface:** Software I²C configured on bus **3** (`/dev/i2c-3`, GPIO 23 & 24)
- **Projector:** TI DLP LightCrafter Display 2000 EVM (`640×360` native nHD, parallel RGB DPI + I²C, originally designed for BeagleBone Black P8/P9 headers)
- **Physical state:** Jumper cables are already physically connected between Pi GPIO and the DLP2000 EVM.
- **Privilege note:** `sudo` password is currently unknown — perform **read-only checks only** (no `sudo` required) and do not modify `config.txt`.

---

## 2. Read-Only Pre-Checks (No `sudo` Required)

Run these commands on the Pi to inspect the current display, DPI config, and I²C state before touching anything:

```bash
# 1. Architecture, OS, and kernel
uname -a
cat /etc/os-release

# 2. Check existing boot configuration for any DPI / I2C overlays already present
cat /boot/firmware/config.txt 2>/dev/null || cat /boot/config.txt

# 3. Check active displays and framebuffer resolution
DISPLAY=:0 xrandr 2>/dev/null || fbset -s 2>/dev/null

# 4. Check exposed I2C bus 3 and USB devices (no sudo if user is in i2c/video groups)
ls -l /dev/i2c*
i2cdetect -y 3 2>/dev/null || true
lsusb
```

---

## 3. Hardware Verification Checklist (`TODO(verify)` Against Official Docs)

### A. GPIO / DPI Parallel RGB Pin Mapping — `TODO(verify)`
- **Reference:** Raspberry Pi *DPI (Display Parallel Interface)* GPIO table (`dpi24` / `RGB888` / `RGB666`) and TI *DLPDLCR2000EVM User's Guide* (DLPU049, P8/P9 connector pinout).
- `TODO(verify)`: Confirm whether the existing jumper wiring uses **24-bit RGB888** (`GPIO0–GPIO27`, which consumes I²C0/ID_SD & ID_SC on GPIO0/1) or **18-bit RGB666** mode, and verify every signal:
  - Pixel clock (`PCLK`), `HSYNC`, `VSYNC`, `DE` (Data Enable)
  - RGB data lines (`R0..R7`, `G0..G7`, `B0..B7`)
  - Ground (`GND`) continuity and 3.3 V / 5 V power supply requirements of the EVM (`5 V DC` barrel jack on the EVM!)

### B. Boot Overlay & `640×360` Timing — `TODO(verify)`
- **Reference:** Raspberry Pi `dtoverlay=dpi24` / `dpi_output_format` / `hdmi_timings` / `dpi_timings` documentation, and TI DLPDLCR2000EVM `640×360` parallel RGB timing specs (pixel clock, front/back porch, sync width, sync polarity).
- `TODO(verify)`: Do **not** edit `/boot/firmware/config.txt` until:
  1. You have verified the exact `dpi_output_format` bitmask and `dpi_timings` against DLPU049 + Raspberry Pi docs, and
  2. You have `sudo` access (or a backup SD card).

### C. I²C Bus & DLPC2607 Initialization — `TODO(verify)`
- **Reference:** TI *DLPC2607 Programmer's Guide* (DLPU013) / *DLPDLCR2000EVM User's Guide* (DLPU049).
- `TODO(verify)`:
  - Software I²C bus **3** (`/dev/i2c-3`, GPIO 23 & 24) is present; verify with `i2cdetect -y 3` whether the EVM responds on bus 3.
  - Verify the 7-bit I²C address of the DLPC2607 controller in DLPU013/DLPU049 before sending any `smbus2` / `i2cset` command to switch input source to parallel RGB `640×360`.
  - Verify whether the EVM powers up into its built-in splash screen (`TI` logo) on external 5 V power even before Pi DPI starts.

---

## 4. Day-1 Display & VTK Acceptance Tests (Run in `vtk-env`)

```bash
# 1. Verify Python & VTK version in vtk-env (expected: 9.7.2)
source ~/vtk-env/bin/activate
python3 -c "import vtk; print(vtk.vtkVersion.GetVTKVersion())"

# 2. Test 640x360 alignment pattern on active display (uses VTK fallback if cv2 is absent)
python3 pi/scripts/test_dpi_pattern.py --windowed --seconds 10

# 3. Test VTK fullscreen 640x360 STL rendering on LIVER_0001
python3 pi/scripts/test_vtk_fullscreen.py /home/betic/liver_projection/cases/LIVER_0001 --frames 60
# If Pi OpenGL complains, retry with Mesa override (§11):
MESA_GL_VERSION_OVERRIDE=3.3 python3 pi/scripts/test_vtk_fullscreen.py /home/betic/liver_projection/cases/LIVER_0001 --frames 60

# 4. Probe depth camera SDK & USB devices (no sudo)
python3 pi/scripts/test_camera.py --probe-only
```

---

## 5. Day-1 Fallbacks (Section 11)
- **DLP2000 DPI fails to lock / no sudo to adjust boot overlay:** Connect any standard **HDMI projector** (or monitor at `640×360` / scaled) to the Pi's micro-HDMI port to keep M3–M7 on schedule; treat DPI as a stretch goal once `sudo` + DLPU049 pin/register verification are complete.
- **VTK OpenGL fails on Pi 4:** Try `MESA_GL_VERSION_OVERRIDE=3.3`; if still blocked, verify `libgl1-mesa-dri` / VTK wheel compatibility.
- **OS30A ARM64 SDK missing:** Run the OS30A camera on the Windows laptop and stream detected 3D marker coordinates `(N, 3)` to the Pi over TCP/JSON.
