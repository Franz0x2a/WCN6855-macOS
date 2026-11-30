# Qualcomm FastConnect 6900 (WCN6855 / QCNFA765) macOS Bring-Up Guide

Branch `wcn6855` ports [`Marc051297/WCN7850-macOS`](https://github.com/Marc051297/WCN7850-macOS) to Qualcomm FastConnect 6900 (**WCN6855 / QCNFA765**), targeting:

- **Target laptop**: ASUS TUF A14 / 天选 Air 2024 (`FA401UU`)
- **Wi-Fi (PCIe)**: `PCI\VEN_17CB&DEV_1103&SUBSYS_A84D11AD&REV_01` (Lite-On OEM WCN6855; BDF calibration verified present in `board-2.bin`)
- **Bluetooth (USB)**: `USB\VID_04CA&PID_3A26&REV_0001` (`idVendor = 1226`, `idProduct = 14886`; Linux `BTUSB_QCA_WCN6855`)

---

## 1. Summary of Changes

### Bluetooth (`bluetooth/`)
- **`bluetooth/Info.plist`**: Added `BluetoothWCN6855_04ca_3a26` (`1226` / `14886`) plus standard WCN6855 USB IDs (`0489:e0c8`, `0489:e0d0`, `0489:e0e2`, `0cf3:e600`, `13d3:3566`, `13d3:3567`).
- **`bluetooth/kext/QcaBluetooth.cpp`**: Already includes WCN6855 ROM/RAM version tables (`0x00130100`, `0x00130200`, `0x00130201`, `_gf` variants, and post-NVM reset wait); added a generic NVM fallback (`nvm_usb_<rom>[_gf].bin`) if a board-specific NVM is absent.
- **`bluetooth/scripts/fetch-firmware.sh` & `bluetooth/firmware/SHA256SUMS`**: Added WCN6855 2.0 (`00130200`) and 2.1 (`00130201`) rampatch + NVM images from `linux-firmware` (`20260309`).

### Wi-Fi (`wifi/`)
- **`wifi/Info.plist` & `wifi/airport/Info.plist`**: Updated PCI match to `0x110317cb`.
- **`wifi/scripts/fetch-firmware.sh` & `wifi/firmware/SHA256SUMS`**: Fetches `ath11k/WCN6855/hw2.0/{amss.bin,m3.bin,board-2.bin,regdb.bin}` as `qwx-wcn6855-hw2.0-*`.
- **`wifi/controller/ItlQwz.cpp` & `wifi/qwz/qwz_compat.{h,cpp}`**:
  - Updated `ItlQwz::qwz_match()` to `PCI_PRODUCT_QUALCOMM_QCNFA765` (`0x1103`) and `getFirmwareName()` to `"qwx-wcn6855-hw2.0"`.
  - Added `qwx-wcn6855-hw2.1-*` -> `qwx-wcn6855-hw2.0-*` fallback in `loadfirmware()`.
- **`wifi/scripts/port/port_qwx.py` & `wifi/qwz/`**:
  - Ported OpenBSD `qwx(4)` (`qwxreg.h`, `qwxvar.h`, `qwx.c`, `if_qwx_pci.c` from `openbsd/src@0a0964b`) into `wifi/qwz/`.
  - Added `wifi/qwz/qwz_awdl_stubs.cpp` and excluded WCN7850-specific AWDL/monitor files (`qwz_mon.c`, `qwz_awdl0.c`, `qwz_awdl_cell.c`, `qwz_awdlx.cpp`) in `wifi/build.sh` so initial bring-up focuses on `QwzMac.kext` + HeliPort.

---

## 2. Building on macOS (or via GitHub Actions)

### Option A: GitHub Actions (`.github/workflows/build-wcn6855.yml`)
Push the `wcn6855` branch to GitHub to run `macos-15` builds for both `BluetoothWCN7850.kext` and `QwzMac.kext` automatically.

### Option B: Build Locally on macOS
Requires Xcode Command Line Tools (`xcode-select --install`) and internet access on first run to clone `MacKernelSDK`:

1. **Build Bluetooth first** (recommended to validate kext loading & OpenCore injection first):
   ```bash
   cd bluetooth
   ./scripts/fetch-firmware.sh
   ./build.sh
   # Output: bluetooth/build/BluetoothWCN7850.kext
   ```

2. **Build Wi-Fi (`QwzMac.kext`)**:
   ```bash
   cd wifi
   ./scripts/fetch-firmware.sh
   PRODUCT=QwzMac ./build.sh
   # Output: wifi/build/QwzMac.kext
   ```

> **Note if `clang++` reports remaining C-to-C++ implicit casts in `qwz.c` or `if_qwz_pci.c`**:
> Because `build.sh` compiles `.c` files as C++14 (`-x c++`) and this port was generated on Windows without `clang++`, any remaining implicit `void *` / enum casts can be auto-patched on macOS using the repo's own helper:
> ```bash
> cat wifi/build/obj-qwzmac/qwz_qwz.c.o.log > /tmp/diag.txt
> python3 wifi/scripts/port/cxx_casts.py /tmp/diag.txt wifi/qwz/qwz.c
> PRODUCT=QwzMac ./wifi/build.sh
> ```
> (Repeat if needed for `if_qwz_pci.c` or fix any `MANUAL` lines printed by `cxx_casts.py`.)

---

## 3. OpenCore `config.plist` Setup

1. **USB Port Mapping**: Ensure the internal USB port hosting Bluetooth (`04CA:3A26`) is mapped within the 15-port limit (`USBMap` / `UTBMap`).
2. **Kext Load Order (`Kernel -> Add`)**:
   1. `Lilu.kext`
   2. `BlueToolFixup.kext` (from BrcmPatchRAM / repo's `bluetooth/patches/`)
   3. `IntelBTPatcher.kext`
   4. `BluetoothWCN7850.kext`
   5. `QwzMac.kext` (disable/remove `itlmt7922` / `AirportItlwm` if present)
   6. Install **HeliPort.app** for Wi-Fi UI management with `QwzMac.kext`.
3. **Recommended Boot Arguments (`boot-args`)**:
   - Required for Qualcomm BLE pairing/continuity with `BlueToolFixup`:
     ```
     -btlfxlemask
     ```
   - Optional Bluetooth bisection (`1`=open/version, `2`=USB bulk, `3`=rampatch, `4`=NVM):
     ```
     qcabt_stage=4
     ```
   - Optional Wi-Fi bisection (`1..12` in `ItlQwz` / `if_qwz_pci.c`):
     ```
     qwz_stage=8
     ```

---

## 4. Collecting Logs for Debugging

### Bluetooth Status & Logs
```bash
ioreg -r -c BluetoothWCN7850 -w0 | grep -E '"(VersionInfo|Stage|RomVersion|PatchVersion|Status|RampatchFile|NvmFile|LastResult|FirmwareLoaded|Log)"'
```

### Wi-Fi Bring-Up Logs
```bash
./wifi/scripts/qwz-log.sh
```
Or inspect IORegistry directly:
```bash
ioreg -l -w0 | grep -E '"QwzMac(Stage|Log|Version|Crumb)"'
```
