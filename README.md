<table border="0">
  <tr>
    <td>
      <!-- VERSION -->v6.07.04<br>
      <!-- DATE -->07-Jul-2026<br>
      macOS &nbsp;|&nbsp; Windows &nbsp;|&nbsp; Linux<br>
      <a href="https://landenlabs.com">Home</a>
    </td>
    <td>
      <a href="https://landenlabs.com">
        <img src="screens/landenlabs_400.webp" width="300" alt="LanDen Labs">
      </a>
    </td>
  </tr>
</table>

<img src="icon.png" width="72" align="left" alt="bit-viewer icon">

# bit-viewer

A Qt GUI hex viewer for binary data with a configurable bit-packing decode pane.
The left pane shows a classic hex dump (offset + hex bytes + optional ASCII); the
right pane decodes the same bytes as configurable bit-packed samples (continuous,
grouped/padded, or native 8-bit), displayed as hex or decimal. An optional image
viewer renders decoded samples as a rainbow-palette PNG.

**By [LanDen Labs](https://github.com/landenlabs) (2026)**

---

## Screenshots

**Command line help**

<img src="screens/command-line.png" alt="bit-viewer --help output" width="800">

**Main viewer with 2D histogram image**

<img src="screens/main-histogram.png" alt="bit-viewer main window with a 2D histogram image of decoded samples" width="800">

**Main viewer with 2D color image**

<img src="screens/main-image.png" alt="bit-viewer main window with a 2D rainbow-palette color image of decoded samples" width="800">

---

## Features

- **Dual-pane layout.** Left pane: classic hex dump with offset gutter, alternating-column
  coloring, and optional ASCII column. Right pane: decoded samples aligned to the same rows.
- **Three decode modes.**
  - `native` — one 8-bit sample per byte.
  - `continuous` — samples packed back-to-back across byte boundaries (e.g. 9-bit).
  - `grouped` — N samples per M-byte group; leftover bits are treated as padding.
- **Configurable bit width (1–64 bits), bit order (MSB or LSB first), and signed/unsigned.**
- **Cross-pane selection sync.** Click, or click-and-drag to select a range, in the hex,
  ASCII, or decoded pane to highlight the same bytes/samples across all three — exact
  bit-level mapping at all times. Press `Ctrl+C` (or right-click → Copy) to copy the
  selection as offset/length/bit-width plus hex, ASCII, and decoded-value rows.
- **Light / dark theme.** Toggle button (◑) on the toolbar switches the whole app —
  toolbar, dialogs, and the hex/ascii/decode pane — between light and dark.
- **Image viewer.** Decode a W×H block of samples into a rainbow-palette PNG. Navigate
  forward/backward through consecutive image chunks, auto-scale colors to min/max, and
  save the result as a PNG file.
- **Histogram.** Toggle to display a histogram of the decoded sample values (matplotlib
  if installed, otherwise a dependency-free QPainter fallback).
- **Headless mode.** `--dump N` prints the first N decoded samples to stdout without
  opening the GUI.
- **Self-test mode.** `--selftest` verifies the unpacker against known bit-pack encodings.
- **App icon.** `icon.png` shows in the window title bar, the macOS Dock / Windows taskbar
  while running, and the About dialog. Release builds bake it into the binary itself
  (`icon.icns` on macOS, `icon.ico` on Windows).
- **PyQt5 / PyQt6 compatible.** Tries PyQt5 first, falls back to PyQt6 automatically.
- **Standard CLI.** `--version`, `--help`, clean Ctrl-C handling, full traceback on error.

---

## Requirements

- Python 3.9 or later
- PyQt5 **or** PyQt6
- matplotlib (optional — enables the histogram image view)

```
pip install PyQt5          # or PyQt6
pip install matplotlib     # optional
```

---

## Installation

### Run from source

```bash
git clone https://github.com/landenlabs/bit-viewer.git
cd bit-viewer
python bit-viewer.py --help
```

### Build a standalone binary

**macOS / Linux**

```bash
pyinstaller --onefile --name bit-viewer bit-viewer.py
```

**Windows**

```powershell
pyinstaller --onefile --name bit-viewer bit-viewer.py
```

Both commands use [PyInstaller](https://pyinstaller.org) to produce a self-contained executable.

Pushing a `v*` tag (e.g. `v1.0.0`) triggers `.github/workflows/build.yml`, which builds
macOS and Windows binaries and publishes them to a GitHub Release automatically.

---

## Usage

### Open a file in the GUI

```bash
# Open directly
python bit-viewer.py mybinary.bin

# Start with 9-bit continuous MSB decode
python bit-viewer.py --mode continuous --bits 9 mybinary.bin

# Start with grouped decode: 2 samples per 3-byte group
python bit-viewer.py --mode grouped --bits 9 --group-bytes 3 --samples-per-group 2 mybinary.bin

# LSB-first, signed samples
python bit-viewer.py --mode continuous --bits 9 --order lsb --signed mybinary.bin
```

### Headless sample dump

```bash
# Print the first 32 decoded samples
python bit-viewer.py --dump 32 --mode continuous --bits 9 mybinary.bin
```

Sample output:

```
# mode=continuous bits=9 order=msb signed=False  bytes/row=18 samples/row=16  total=1024 bytes
  #0      @0x0      255  0xFF
  #1      @0x1      128  0x80
  ...
```

### Self-test

```bash
python bit-viewer.py --selftest
```

### CLI flags

| Flag | Purpose |
| ---- | ------- |
| `--mode` | `native` / `continuous` / `grouped` (prefix ok) |
| `--bits` | Bit width per sample (default: 9) |
| `--group-bytes` | Bytes per group in grouped mode (default: 3) |
| `--samples-per-group` | Samples per group in grouped mode (default: 2) |
| `--order` | `msb` or `lsb` bit order (default: msb) |
| `--signed` | Treat samples as two's-complement signed |
| `--bytes-per-row` | Target bytes/row in the hex pane (default: 16) |
| `--dump N` | Headless: print first N decoded samples and exit |
| `--selftest` | Run unpacker self-tests and exit |
| `--version` | Print version and exit |
| `--help` | Show full usage and examples |

---

## Project structure

```
bit-viewer/
├── bit-viewer.py               # Main script (single-file GUI + CLI)
├── version.py                  # Version string (__version__)
├── VERSION                     # Bare X.Y.Z, mirrors version.py
├── set-version.bash            # Bump version, commit, tag, push
├── icon.png                    # App icon: title bar, Dock/taskbar, About dialog, README
├── icon.icns                   # App icon baked into the macOS release build
├── icon.ico                    # App icon baked into the Windows release build
├── requirements.txt
├── README.md
├── LICENSE
├── screens/                    # Images used in this README
└── .github/workflows/build.yml # Tag-triggered build + GitHub Release
```

---

## Releasing

Versions are bumped with `set-version.bash`, run from the repo root:

```bash
./set-version.bash -version 1.0.1 -message "Fix grouped-mode padding"
```

This updates `VERSION`, `version.py` (`__version__`), and the `<!-- VERSION -->v6.07.04 /
`<!-- DATE -->07-Jul-2026
which triggers the release build above. The in-app "Built" date (About dialog) is
derived from `version.py`'s file timestamp, so it tracks the last version bump.

---

## License

Apache 2.0 © [LanDen Labs](https://github.com/landenlabs) 2026
