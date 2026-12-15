# Brother HL-2270DW Driver for macOS (hl2270dw-macos V2)

A community-rebuilt CUPS driver for the **Brother HL-2270DW** laser printer on macOS. Universal binary: runs natively on Apple silicon and Intel Macs. Version **2.0.0**.

V2 is a cleaned-up, hardened revision of Jon Marler's [hl2270dw-macos](https://github.com/jmarler/hl2270dw-macos) 1.1.0, which is in turn based on [brlaser](https://github.com/Owl-Maintain/brlaser). It is not an official release of either project and is not affiliated with or endorsed by their authors or by Brother Industries.

> Supported printer: the Brother HL-2270DW only.

## What changed from 1.1.0

Print output is the same. For normal jobs the data sent to the printer is **byte-identical** to 1.1.0, checked on 71 sample jobs.

- **Printing is not held up by status checks.** Pages are sent first. The SNMP toner and status check runs after the job, with a 1 second timeout. When the printer is slow to answer, this saves about 2 to 6 seconds. The printer's own warm-up time is unchanged.
- **Damaged print data can't crash the filter.** Page headers are validated before use. In 500 fuzzing cases there were zero crashes; version 1.1.0 crashed on some of the same inputs.
- **A cut-off page is an error.** A truncated page now fails the job with a clear message instead of printing half blank and reporting success.
- **Removed unused inherited brlaser code:** the generic rastertobrlaser filter, a ~900-line list of other Brother models, the brdecode and debug tools, and commented-out code.
- **Modern build and tests:** target-based CMake, C++17, sanitizer tests (ASan/UBSan), a fuzzer, shellcheck, and CI.

See [NOTICE](NOTICE), [ChangeLog](ChangeLog) and [docs/snmp-latency.md](docs/snmp-latency.md) for details. The full feature and option reference from 1.1.0 is in [README-DETAILS.md](README-DETAILS.md).

## Size compared with 1.1.0

V2's driver source is about a quarter smaller than 1.1.0, mostly from removing unused code inherited from brlaser. The added size went into tests.

| | 1.1.0 | 2.0.0 (V2) | Change |
|---|---|---|---|
| Driver source files (`src/`, .cc/.h) | 19 | 15 | 4 fewer |
| Driver source lines | 2,281 | 1,709 | 572 fewer (25%) |
| Driver source bytes | 69,687 | 58,576 | 11,111 fewer (16%) |
| Test files | 11 | 16 | 5 more |
| Test lines | 1,945 | 2,903 | 958 more |

Across the project, 27 files changed, with 1,948 lines removed and 1,674 added. The largest single removal was a 902-line list of other Brother printer models.

## macOS compatibility

- **Minimum:** macOS 11 Big Sur (2020) or later. The build sets `CMAKE_OSX_DEPLOYMENT_TARGET` to 11.0, and both the Apple silicon and Intel filters are marked `minos 11.0`. macOS 10.15 Catalina and earlier, including the 2017–2019 releases, are **not supported**.
- **Built and installed on:** macOS 27.2.1 on Apple silicon (built with the macOS 27.2 SDK).
- **Not tested separately:** the macOS versions between 11 and 27, and Intel Macs. They meet the minimum but haven't been checked one by one.

## Install

1. Download `hl2270dw-macos-2.0.0.pkg` from the [Releases](../../releases) page (or `release/hl2270dw-macos-2.0.0.pkg` in this repo). A zip with the install guide is also there.
2. Install it, either way:
   - **Terminal:**
     `sudo installer -pkg ~/Downloads/hl2270dw-macos-2.0.0.pkg -target /`
   - **Double-click** the package. It is not signed by Apple (ad-hoc), so macOS will say it can't be verified. Open System Settings, go to Privacy & Security, scroll down and click **Open Anyway**, then follow the installer.
3. Add the printer: System Settings > Printers & Scanners > Add Printer, choose "Brother HL-2270DW series", and pick the driver "Brother HL-2270DW series hl2270dw-macos".
   If the printer already exists with 1.1.0, switch its queue:
   `sudo lpadmin -p Brother_HL_2270DW -P "/Library/Printers/PPDs/Contents/Resources/Brother HL-2270DW series hl2270dw-macos.gz"`
4. Check: `pkgutil --pkg-info io.github.jmarler.hl2270dw-macos` should show version 2.0.0.

The package keeps the same identifier and install locations as 1.1.0, so it replaces it in place and existing queues keep working.

## Roll back to 1.1.0

Install the signed 1.1.0 package from [Jon Marler's releases](https://github.com/jmarler/hl2270dw-macos/releases), then re-point the queue with the `lpadmin` command above.

If the installer refuses, run `sudo /Library/Printers/hl2270dw/uninstall.sh` first. On the original build machine, a copy of the 1.1.0 package is also saved at `~/Desktop/hl2270dw-v1-backup-2026-12-14/hl2270dw-macos-1.1.0.pkg`.

To remove the driver completely: `sudo /Library/Printers/hl2270dw/uninstall.sh`.

## Building from source

See the CMake files and `macos/build-pkg.sh` (builds the universal installer package). Tests run with CTest; set `HL2270DW_SANITIZE` for sanitizer builds.

## Testing notes

Real-printer testing was done on one HL-2270DW over Ethernet. Other connections and macOS versions have not been tested separately. Use at your own risk.

## Credits and license

- Jon Marler: [hl2270dw-macos](https://github.com/jmarler/hl2270dw-macos) 1.0.0 and 1.1.0, the macOS driver this is based on.
- Peter De Wachter and the Owl-Maintain maintainers: [brlaser](https://github.com/Owl-Maintain/brlaser), the foundation of the driver (see [README.brlaser.md](README.brlaser.md)).

Licensed under the **GNU General Public License, version 2 or (at your option) any later version**. See [COPYING](COPYING). Source is included, and the software comes with **NO WARRANTY**. Files changed or added for V2 say so in their headers.
