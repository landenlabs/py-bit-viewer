#!/usr/bin/env python3
# ----------------------------------------------------------------------
# Copyright (c) 2026 LanDen Labs - Dennis Lang
# https://landenlabs.com
# ----------------------------------------------------------------------
"""Qt GUI hex viewer for binary data with configurable bit-packing decode.

Left pane is a classic hex dump (offset + 8/16 hex bytes + optional ASCII).
Right pane shows the same bytes decoded as configurable bit-packed samples
(continuous N-bit, grouped/padded, or native 8-bit), as hex or decimal.

Rows are aligned to whole-sample boundaries, so every decoded value sits
fully inside its row and hex<->decoded selection stays exactly in sync.
"""

import sys
import os
import re
import math
import argparse
import traceback
import warnings
from datetime import datetime
from urllib.parse import urlparse

warnings.filterwarnings("ignore", message=".*urllib3 v2 only supports OpenSSL.*")

try:
    import requests
    HAS_REQUESTS = True
except ImportError:
    HAS_REQUESTS = False

from version import __version__

_QT_EXEC = "exec_"   # overridden to "exec" for PyQt6 below

try:
    from PyQt5.QtWidgets import (
        QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
        QLabel, QPushButton, QSpinBox, QComboBox, QCheckBox, QFileDialog,
        QAbstractScrollArea, QSizePolicy, QFrame, QDialog, QLineEdit,
        QScrollArea, QFormLayout, QToolTip, QToolButton, QMenu,
        QButtonGroup, QShortcut, QTableWidget, QTableWidgetItem, QHeaderView,
        QAbstractItemView, QSlider, QAbstractSpinBox,
    )
    from PyQt5.QtCore import Qt, pyqtSignal, QRect, QPoint, QRegularExpression
    from PyQt5.QtGui import (
        QFont, QFontMetrics, QPainter, QColor, QPen, QImage, QPixmap,
        QIntValidator, QCursor, QIcon, QKeySequence, QPalette,
        QRegularExpressionValidator,
    )
except ImportError:
    try:
        from PyQt6.QtWidgets import (
            QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
            QLabel, QPushButton, QSpinBox, QComboBox, QCheckBox, QFileDialog,
            QAbstractScrollArea, QSizePolicy, QFrame, QDialog, QLineEdit,
            QScrollArea, QFormLayout, QToolTip, QToolButton, QMenu,
            QButtonGroup, QTableWidget, QTableWidgetItem, QHeaderView,
            QAbstractItemView, QSlider, QAbstractSpinBox,
        )
        from PyQt6.QtCore import Qt, pyqtSignal, QRect, QPoint, QRegularExpression
        from PyQt6.QtGui import (
            QFont, QFontMetrics, QPainter, QColor, QPen, QImage, QPixmap,
            QIntValidator, QCursor, QIcon, QKeySequence, QPalette, QShortcut,
            QRegularExpressionValidator,
        )
        # PyQt6 renamed enums — wire compat aliases onto the Qt/class objects
        Qt.AlignLeft            = Qt.AlignmentFlag.AlignLeft
        Qt.AlignRight           = Qt.AlignmentFlag.AlignRight
        Qt.AlignVCenter         = Qt.AlignmentFlag.AlignVCenter
        Qt.AlignCenter          = Qt.AlignmentFlag.AlignCenter
        Qt.LeftButton           = Qt.MouseButton.LeftButton
        Qt.StrongFocus          = Qt.FocusPolicy.StrongFocus
        Qt.ScrollBarAsNeeded    = Qt.ScrollBarPolicy.ScrollBarAsNeeded
        Qt.ScrollBarAlwaysOff   = Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        Qt.KeepAspectRatio      = Qt.AspectRatioMode.KeepAspectRatio
        Qt.FastTransformation   = Qt.TransformationMode.FastTransformation
        Qt.Horizontal           = Qt.Orientation.Horizontal
        Qt.transparent          = Qt.GlobalColor.transparent
        Qt.black                = Qt.GlobalColor.black
        Qt.white                = Qt.GlobalColor.white
        Qt.ItemIsEditable       = Qt.ItemFlag.ItemIsEditable
        QSizePolicy.Expanding   = QSizePolicy.Policy.Expanding
        QSizePolicy.Fixed       = QSizePolicy.Policy.Fixed
        QFrame.VLine            = QFrame.Shape.VLine
        QFrame.StyledPanel      = QFrame.Shape.StyledPanel
        QImage.Format_Indexed8  = QImage.Format.Format_Indexed8
        QImage.Format_RGBA8888  = QImage.Format.Format_RGBA8888
        QImage.Format_ARGB32    = QImage.Format.Format_ARGB32
        QKeySequence.Copy       = QKeySequence.StandardKey.Copy
        Qt.Key_Escape           = Qt.Key.Key_Escape
        QPainter.Antialiasing   = QPainter.RenderHint.Antialiasing
        QAbstractItemView.SelectRows    = QAbstractItemView.SelectionBehavior.SelectRows
        QAbstractItemView.DoubleClicked = QAbstractItemView.EditTrigger.DoubleClicked
        QHeaderView.ResizeToContents    = QHeaderView.ResizeMode.ResizeToContents
        QHeaderView.Fixed               = QHeaderView.ResizeMode.Fixed
        QAbstractSpinBox.NoButtons      = QAbstractSpinBox.ButtonSymbols.NoButtons
        QPalette.Window          = QPalette.ColorRole.Window
        QPalette.WindowText      = QPalette.ColorRole.WindowText
        QPalette.Base            = QPalette.ColorRole.Base
        QPalette.AlternateBase   = QPalette.ColorRole.AlternateBase
        QPalette.Text            = QPalette.ColorRole.Text
        QPalette.Button          = QPalette.ColorRole.Button
        QPalette.ButtonText      = QPalette.ColorRole.ButtonText
        QPalette.ToolTipBase     = QPalette.ColorRole.ToolTipBase
        QPalette.ToolTipText     = QPalette.ColorRole.ToolTipText
        QPalette.Highlight       = QPalette.ColorRole.Highlight
        QPalette.HighlightedText = QPalette.ColorRole.HighlightedText
        _QT_EXEC = "exec"
    except ImportError:
        print("Error: PyQt5 or PyQt6 required.  Install: pip install PyQt5", file=sys.stderr)
        sys.exit(1)


VERSION = "v%s" % __version__


def _build_date():
    """Release/build date, derived from version.py's mtime — set-version.bash
    rewrites version.py on every release, so this tracks the last publish."""
    target = os.path.join(os.path.dirname(os.path.abspath(__file__)), "version.py")
    try:
        return datetime.fromtimestamp(os.path.getmtime(target)).strftime("%d-%b-%Y")
    except OSError:
        return "unknown"


def resource_path(name):
    """Locate a bundled resource (e.g. icon.png) both when run from source
    and when frozen by PyInstaller, which unpacks --add-data into _MEIPASS."""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, name)


def app_icon():
    """QIcon for icon.png, or a null QIcon if the resource is missing."""
    path = resource_path("icon.png")
    return QIcon(path) if os.path.isfile(path) else QIcon()


# ---------------------------------------------------------------------------
# Data loading helpers (local file or http(s) URL)
# ---------------------------------------------------------------------------

def is_url(source):
    return urlparse(source).scheme in ('http', 'https')


def load_bytes(source):
    """Read the full contents of a local file path or an http(s) URL."""
    if is_url(source):
        if not HAS_REQUESTS:
            raise RuntimeError("requests not installed — run: pip install requests")
        resp = requests.get(source, headers={"User-Agent": "bit-viewer.py", "accept": "*/*"})
        resp.raise_for_status()
        return resp.content
    with open(source, "rb") as fh:
        return fh.read()


def _display_name(path):
    """Short label for a title bar: basename, with a URL's query/fragment
    stripped first so it doesn't leak into the displayed name."""
    if is_url(path):
        return os.path.basename(urlparse(path).path) or path
    return os.path.basename(path)


# ---------------------------------------------------------------------------
# Theme (light / dark)
# ---------------------------------------------------------------------------
#
# The hex/ascii/decode pane is custom-painted (QPainter), so it can't pick up
# a Qt stylesheet — its palette is a plain dict of QColors, reassigned onto
# the C_* globals below by _set_hex_palette(). Everything else (toolbar,
# dialogs, combo boxes, ...) is themed via QApplication palette + stylesheet,
# same approach as LanDen Labs' adb-log-viewer.

_LIGHT_HEX_PALETTE = dict(
    bg=QColor(253, 253, 250), offset=QColor(150, 150, 150),
    hex=QColor(30, 30, 30), hex_alt=QColor(90, 90, 160),
    ascii=QColor(40, 110, 40), decode=QColor(150, 40, 40),
    sel_byte=QColor(255, 236, 150), sel_samp=QColor(190, 225, 255),
    grid=QColor(225, 225, 225),
    match=QColor(255, 145, 0), match_cur=QColor(255, 179, 71),
)
_DARK_HEX_PALETTE = dict(
    bg=QColor(32, 33, 36), offset=QColor(140, 140, 145),
    hex=QColor(215, 215, 215), hex_alt=QColor(150, 180, 255),
    ascii=QColor(120, 200, 120), decode=QColor(235, 130, 130),
    sel_byte=QColor(120, 95, 15), sel_samp=QColor(40, 75, 120),
    grid=QColor(55, 56, 60),
    match=QColor(255, 152, 0), match_cur=QColor(255, 111, 0),
)

IS_DARK = False   # current theme; flipped by apply_theme()

# Populated by _set_hex_palette() below; HexView/ImageCanvas paintEvent()
# read these as plain module globals so a theme switch takes effect on the
# very next repaint with no per-widget plumbing.
C_BG = C_OFFSET = C_HEX = C_HEX_ALT = C_ASCII = C_DECODE = None
C_SEL_BYTE = C_SEL_SAMP = C_GRID = None
C_MATCH = C_MATCH_CUR = None


def _set_hex_palette(dark):
    global C_BG, C_OFFSET, C_HEX, C_HEX_ALT, C_ASCII, C_DECODE
    global C_SEL_BYTE, C_SEL_SAMP, C_GRID, C_MATCH, C_MATCH_CUR
    p = _DARK_HEX_PALETTE if dark else _LIGHT_HEX_PALETTE
    C_BG, C_OFFSET, C_HEX, C_HEX_ALT = p["bg"], p["offset"], p["hex"], p["hex_alt"]
    C_ASCII, C_DECODE = p["ascii"], p["decode"]
    C_SEL_BYTE, C_SEL_SAMP, C_GRID = p["sel_byte"], p["sel_samp"], p["grid"]
    C_MATCH, C_MATCH_CUR = p["match"], p["match_cur"]


_set_hex_palette(False)   # seed the globals so importing this module is safe


_DARK_QSS = """
QMainWindow, QDialog { background-color: #202124; color: #d0d0d0; }
QLabel { color: #d0d0d0; background-color: transparent; }
QToolButton, QPushButton {
    background-color: #3a3a3a; color: #d0d0d0;
    border: 1px solid #505050; border-radius: 4px; padding: 4px 8px;
}
QToolButton:hover, QPushButton:hover { background-color: #4a4a4a; }
QToolButton:pressed, QPushButton:pressed { background-color: #2d2d2d; }
QToolButton:checked { background-color: #505050; }
QComboBox, QSpinBox, QLineEdit {
    background-color: #3c3c3c; color: #e0e0e0;
    border: 1px solid #505050; border-radius: 4px; padding: 2px 4px;
}
QComboBox QAbstractItemView {
    background-color: #3c3c3c; color: #e0e0e0;
    selection-background-color: #264f78; outline: none;
}
QCheckBox { color: #d0d0d0; }
QStatusBar { background-color: #2a2a2d; color: #c0c0c0; border-top: 1px solid #454545; }
QStatusBar QLabel { background-color: transparent; }
QScrollBar:vertical, QScrollBar:horizontal { background-color: #202124; }
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {
    background-color: #4a4a4a; border-radius: 4px;
}
QToolTip { background-color: #3c3c3c; color: #e0e0e0; border: 1px solid #505050; }
"""


def apply_theme(dark):
    """Switch the whole app between light and dark: Qt palette + stylesheet
    for the standard widgets, plus the hex/ascii/decode pane's own palette.
    Safe to call before a HexView exists; it only repaints ones already on
    screen when the caller updates them afterwards."""
    global IS_DARK
    IS_DARK = bool(dark)
    _set_hex_palette(IS_DARK)
    app = QApplication.instance()
    if app is None:
        return
    app.setStyle("Fusion")
    if IS_DARK:
        pal = QPalette()
        pal.setColor(QPalette.Window,          QColor(45, 45, 48))
        pal.setColor(QPalette.WindowText,      QColor(220, 220, 220))
        pal.setColor(QPalette.Base,            QColor(60, 60, 60))
        pal.setColor(QPalette.AlternateBase,   QColor(53, 53, 53))
        pal.setColor(QPalette.Text,            QColor(220, 220, 220))
        pal.setColor(QPalette.Button,          QColor(58, 58, 58))
        pal.setColor(QPalette.ButtonText,      QColor(220, 220, 220))
        pal.setColor(QPalette.ToolTipBase,     QColor(60, 60, 60))
        pal.setColor(QPalette.ToolTipText,     QColor(220, 220, 220))
        pal.setColor(QPalette.Highlight,       QColor(38, 79, 120))
        pal.setColor(QPalette.HighlightedText, QColor(255, 255, 255))
        app.setPalette(pal)
        app.setStyleSheet(_DARK_QSS)
    else:
        app.setPalette(app.style().standardPalette())
        app.setStyleSheet("")


# ---------------------------------------------------------------------------
# Pure bit-unpacking core (no Qt) — independently testable
# ---------------------------------------------------------------------------

class BitUnpacker:
    """Decodes a byte buffer into fixed-width bit-packed samples.

    mode:
      'native'      — one 8-bit sample per byte
      'continuous'  — samples packed back-to-back across byte boundaries
      'grouped'     — `samples_per_group` samples in `group_bytes` bytes,
                      any leftover bits in the group are padding/filler
    bit_order: 'msb' (first sample uses the most-significant bits) or 'lsb'
    signed: interpret each sample as two's-complement
    """

    def __init__(self, mode='continuous', bit_width=9, group_bytes=3,
                 samples_per_group=2, bit_order='msb', signed=False):
        self.mode = mode
        self.bit_width = max(1, min(64, int(bit_width)))
        self.group_bytes = max(1, int(group_bytes))
        self.samples_per_group = max(1, int(samples_per_group))
        self.bit_order = bit_order
        self.signed = bool(signed)
        if mode == 'native':
            self.bit_width = 8

    # -- row geometry ------------------------------------------------------

    def base_block(self):
        """Smallest (bytes, samples) unit that aligns on a byte boundary."""
        W = self.bit_width
        if self.mode == 'native':
            return 1, 1
        if self.mode == 'grouped':
            return self.group_bytes, self.samples_per_group
        # continuous: lcm(W, 8) bits is the first byte-aligned block
        block_bits = W * 8 // math.gcd(W, 8)
        return block_bits // 8, block_bits // W

    def row_layout(self, target_bytes):
        """Pick (bytes_per_row, samples_per_row) near target, snapped to a
        whole number of base blocks so rows never split a sample."""
        bb, bs = self.base_block()
        blocks = max(1, round(target_bytes / bb))
        return bb * blocks, bs * blocks

    # -- decode ------------------------------------------------------------

    def _finish(self, val):
        if self.signed and val >= (1 << (self.bit_width - 1)):
            val -= (1 << self.bit_width)
        return val

    def _read_block(self, chunk, out, base_bit):
        """Decode one base block (bytes object) -> appends (bit_offset, value).
        bit_offset is relative to the start of the chunk's owning row."""
        W = self.bit_width
        mask = (1 << W) - 1
        nbits = len(chunk) * 8
        nsamp = nbits // W if self.mode == 'continuous' else self.samples_per_group
        nsamp = min(nsamp, nbits // W)
        if self.bit_order == 'msb':
            acc = int.from_bytes(chunk, 'big')
            for j in range(nsamp):
                shift = nbits - (j + 1) * W
                out.append((base_bit + j * W, self._finish((acc >> shift) & mask)))
        else:  # lsb-first: stream bit 0 is the LSB of byte 0
            acc = int.from_bytes(chunk, 'little')
            for j in range(nsamp):
                out.append((base_bit + j * W, self._finish((acc >> (j * W)) & mask)))

    def decode_row(self, data, byte_off, row_bytes):
        """Decode the row starting at byte_off. Returns list of
        (bit_offset_in_row, value). Handles a short final row."""
        chunk = data[byte_off:byte_off + row_bytes]
        out = []
        if self.mode == 'native':
            for i, b in enumerate(chunk):
                out.append((i * 8, self._finish(b) if self.signed else b))
            return out
        if self.mode == 'continuous':
            self._read_block(chunk, out, 0)
            return out
        # grouped: independent base blocks, padding bits ignored
        gb = self.group_bytes
        for g in range(0, len(chunk), gb):
            self._read_block(chunk[g:g + gb], out, g * 8)
        return out

    def _block_values(self, chunk):
        """Decode one base block (bytes) into a flat list of values."""
        W = self.bit_width
        mask = (1 << W) - 1
        if self.mode == 'native':
            return [self._finish(b) if self.signed else b for b in chunk]
        nbits = len(chunk) * 8
        nsamp = (nbits // W if self.mode == 'continuous'
                 else min(self.samples_per_group, nbits // W))
        vals = []
        if self.bit_order == 'msb':
            acc = int.from_bytes(chunk, 'big')
            for j in range(nsamp):
                shift = nbits - (j + 1) * W
                vals.append(self._finish((acc >> shift) & mask))
        else:
            acc = int.from_bytes(chunk, 'little')
            for j in range(nsamp):
                vals.append(self._finish((acc >> (j * W)) & mask))
        return vals

    def decode_samples(self, data, byte_off, count, skip=0):
        """Decode `count` samples starting at the base-block boundary at/just
        below byte_off. Returns (values, actual_start_byte, end_byte) where
        end_byte is the byte just past the consumed data (where the next image
        should begin).

        `skip` (>= 0) drops that many samples between each kept value: take a
        value, step one, add `skip` to reach the next kept value (stride =
        skip + 1). skip=0 yields consecutive samples."""
        step = max(1, int(skip) + 1)
        raw = count * step
        bb, _ = self.base_block()
        start = max(0, (byte_off // bb) * bb)
        if self.mode == 'native':
            seg = data[start:start + raw]
            vals = [self._finish(b) if self.signed else b for b in seg]
            end = min(start + len(seg), len(data))
            return vals[::step][:count], start, end
        out = []
        pos = start
        while len(out) < raw and pos < len(data):
            out.extend(self._block_values(data[pos:pos + bb]))
            pos += bb
        return out[:raw][::step][:count], start, min(pos, len(data))

    def iter_samples(self, data):
        """Yield (byte_lo, byte_hi, value) for every sample across the whole
        buffer, in order. Walks base-block-sized chunks (not the whole
        buffer at once like decode_row's continuous branch does), so this
        stays fast and exact regardless of file size — used by the decimal
        search, which needs every decoded value in the file."""
        if self.mode == 'native':
            for i, b in enumerate(data):
                yield i, i, (self._finish(b) if self.signed else b)
            return
        bb, _ = self.base_block()
        W = self.bit_width
        pos = 0
        n = len(data)
        while pos < n:
            chunk = data[pos:pos + bb]
            out = []
            self._read_block(chunk, out, 0)
            for bit_off, v in out:
                yield pos + bit_off // 8, pos + (bit_off + W - 1) // 8, v
            pos += bb

    def sample_span(self, count, skip=0):
        """Bytes a full image of `count` samples (with `skip`) consumes,
        independent of file length. Used to count/index whole chunks."""
        step = max(1, int(skip) + 1)
        raw = count * step
        bb, bs = self.base_block()
        if self.mode == 'native':
            return raw
        blocks = (raw + bs - 1) // bs   # whole base blocks needed
        return blocks * bb

    def sample_byte_offset(self, start, raw_index):
        """Byte offset where raw sample `raw_index` begins, counting from the
        block-aligned byte `start`."""
        W = self.bit_width
        if self.mode == 'native':
            return start + raw_index
        if self.mode == 'grouped':
            g, within = divmod(raw_index, self.samples_per_group)
            return start + g * self.group_bytes + (within * W) // 8
        return start + (raw_index * W) // 8   # continuous

    # -- formatting --------------------------------------------------------

    def field_chars(self, as_hex):
        if as_hex:
            return max(2, (self.bit_width + 3) // 4)
        lo = -(1 << (self.bit_width - 1)) if self.signed else 0
        hi = (1 << (self.bit_width - 1)) - 1 if self.signed else (1 << self.bit_width) - 1
        return max(len(str(lo)), len(str(hi)))

    def format_value(self, val, as_hex):
        w = self.field_chars(as_hex)
        if as_hex:
            return ("%0*X" % (w, val & ((1 << self.bit_width) - 1)))
        return ("%*d" % (w, val))


# ---------------------------------------------------------------------------
# Search (byte/ascii/decoded-sample search across the whole buffer)
# ---------------------------------------------------------------------------
#
# Each search domain has its own literal-token and regex forms:
#   hex      - raw bytes; regex runs against a canonical "XX XX XX ..." string
#              (2 hex digits/byte, single-space separated).
#   ascii    - regex matches against the same dot-substituted text the ASCII
#              column renders (char index == byte offset 1:1); literal
#              search instead matches the raw bytes directly (bytes.find),
#              skipping that O(n) render entirely.
#   decimal  - decoded *sample values* (via BitUnpacker.iter_samples), not
#              raw bytes; regex runs against a canonical "v v v ..." string
#              of formatted values, tracked with variable-width spans.
# All three return a sorted list of inclusive (byte_lo, byte_hi) ranges.

def _parse_hex_tokens(query):
    """'3F 4F 5F' (or an unspaced run like '3F4F5F') -> bytes."""
    text = query.strip()
    if not text:
        return b""
    tokens = text.split()
    if len(tokens) == 1 and len(tokens[0]) > 2 and len(tokens[0]) % 2 == 0:
        tokens = [tokens[0][i:i + 2] for i in range(0, len(tokens[0]), 2)]
    try:
        return bytes(int(t, 16) for t in tokens)
    except ValueError:
        raise ValueError("invalid hex token in %r" % query)


def search_hex(data, query, use_regex):
    if use_regex:
        canon = " ".join("%02X" % b for b in data)
        ranges = []
        for m in re.finditer(query, canon):
            if m.start() == m.end():
                continue
            ranges.append((m.start() // 3, (m.end() - 1) // 3))
        return ranges
    pattern = _parse_hex_tokens(query)
    if not pattern:
        return []
    ranges = []
    start = 0
    while True:
        idx = data.find(pattern, start)
        if idx < 0:
            break
        ranges.append((idx, idx + len(pattern) - 1))
        start = idx + 1
    return ranges


def _ascii_render(data):
    return "".join(chr(b) if 32 <= b < 127 else "." for b in data)


def search_ascii(data, query, use_regex):
    if not query:
        return []
    if use_regex:
        text = _ascii_render(data)
        ranges = []
        for m in re.finditer(query, text):
            if m.start() == m.end():
                continue
            ranges.append((m.start(), m.end() - 1))
        return ranges
    # Literal search: match the raw bytes directly (fast C-level bytes.find)
    # instead of building an O(n) rendered-text copy of the whole buffer.
    try:
        pattern = query.encode("latin1")
    except UnicodeEncodeError:
        raise ValueError("query contains non-byte characters: %r" % query)
    ranges = []
    start = 0
    while True:
        idx = data.find(pattern, start)
        if idx < 0:
            break
        ranges.append((idx, idx + len(pattern) - 1))
        start = idx + 1
    return ranges


def _parse_int_tokens(query):
    text = query.strip()
    if not text:
        return []
    try:
        return [int(t) for t in text.replace(",", " ").split()]
    except ValueError:
        raise ValueError("invalid integer in %r" % query)


def search_decimal(data, unpacker, query, use_regex):
    samples = list(unpacker.iter_samples(data))   # (byte_lo, byte_hi, value)
    if not samples:
        return []
    if use_regex:
        parts, spans = [], []
        pos = 0
        for byte_lo, byte_hi, v in samples:
            s = str(v)
            spans.append((pos, pos + len(s), byte_lo, byte_hi))
            parts.append(s)
            pos += len(s) + 1
        canon = " ".join(parts)
        ranges = []
        for m in re.finditer(query, canon):
            if m.start() == m.end():
                continue
            hit = [sp for sp in spans if sp[1] > m.start() and sp[0] < m.end()]
            if hit:
                ranges.append((min(h[2] for h in hit), max(h[3] for h in hit)))
        return ranges
    tokens = _parse_int_tokens(query)
    if not tokens:
        return []
    values = [v for _, _, v in samples]
    n = len(tokens)
    ranges = []
    if n == 1:
        tok = tokens[0]
        for i, v in enumerate(values):
            if v == tok:
                ranges.append((samples[i][0], samples[i][1]))
        return ranges
    # Multi-value sequence: only compare the full slice where the first
    # value already matches, instead of slicing/comparing at every offset.
    first = tokens[0]
    for i in range(len(values) - n + 1):
        if values[i] == first and values[i:i + n] == tokens:
            ranges.append((samples[i][0], samples[i + n - 1][1]))
    return ranges


# ---------------------------------------------------------------------------
# Virtualized painted hex/decode view
# ---------------------------------------------------------------------------

class HexView(QAbstractScrollArea):
    """Paints only the visible rows, so multi-MB files scroll smoothly."""

    selectionChanged = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = b""
        self.unpacker = BitUnpacker()
        self.bytes_per_row = 16
        self.samples_per_row = 16
        self.target_bytes = 16
        self.show_ascii = True
        self.show_decode = True          # decoded-samples pane visible (bits > 0)
        self.hex_decode = False          # decoded pane as hex (True) or decimal
        self.sel_byte = None             # global byte index, or None
        self.sel_samples = set()         # global sample indices to highlight
        self.sel_bytes = set()           # global byte indices to highlight
        self._drag_anchor = None         # (lo, hi) byte range where a drag started
        self.search_ranges = []          # sorted [(lo, hi), ...] byte ranges
        self.search_cur = -1             # index into search_ranges, or -1

        self.setFocusPolicy(Qt.StrongFocus)
        f = QFont("Menlo")
        f.setStyleHint(QFont.StyleHint.TypeWriter if _QT_EXEC == "exec"
                       else QFont.TypeWriter)
        f.setPointSize(12)
        self.setFont(f)
        self.viewport().setBackgroundRole(self.viewport().backgroundRole())
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        self.verticalScrollBar().valueChanged.connect(self.viewport().update)
        self.horizontalScrollBar().valueChanged.connect(self.viewport().update)
        self._recompute()

    # -- public config -----------------------------------------------------

    def set_data(self, data):
        self.data = data or b""
        self.sel_byte = None
        self.sel_bytes.clear()
        self.sel_samples.clear()
        self._drag_anchor = None
        self.search_ranges = []
        self.search_cur = -1
        self._recompute()
        self.selectionChanged.emit()

    def set_unpacker(self, unpacker, target_bytes=None):
        self.unpacker = unpacker
        if target_bytes is not None:
            self.target_bytes = target_bytes
        self._recompute()

    def set_show_ascii(self, on):
        self.show_ascii = bool(on)
        self._recompute()

    def set_show_decode(self, on):
        self.show_decode = bool(on)
        self._recompute()

    def set_hex_decode(self, on):
        self.hex_decode = bool(on)
        self._recompute()

    # -- geometry ----------------------------------------------------------

    def _recompute(self):
        fm = QFontMetrics(self.font())
        self.ch = fm.horizontalAdvance("0")
        self.line_h = fm.height() + 4
        self.ascent = fm.ascent()
        if self.show_decode:
            self.bytes_per_row, self.samples_per_row = \
                self.unpacker.row_layout(self.target_bytes)
        else:
            self.bytes_per_row = max(1, self.target_bytes)
            self.samples_per_row = 0
        bpr = self.bytes_per_row

        # x positions in pixels (relative to content origin)
        self.x_off = 6
        self.off_chars = max(6, len("%X" % max(1, len(self.data))))
        self.x_hex = self.x_off + (self.off_chars + 2) * self.ch
        # hex: each byte = "XX " (3 chars) + extra space every 8 bytes
        self.hex_w = (bpr * 3 + (bpr - 1) // 8) * self.ch
        self.x_ascii = self.x_hex + self.hex_w + 2 * self.ch
        if self.show_ascii:
            self.ascii_w = bpr * self.ch
            self.x_dec = self.x_ascii + self.ascii_w + 2 * self.ch
        else:
            self.ascii_w = 0
            self.x_dec = self.x_hex + self.hex_w + 2 * self.ch
        if self.show_decode:
            self.fc = self.unpacker.field_chars(self.hex_decode)
            self.dec_field_w = (self.fc + 1) * self.ch
            self.dec_w = self.samples_per_row * self.dec_field_w
        else:
            self.fc = 0
            self.dec_field_w = 0
            self.dec_w = 0
        self.content_w = self.x_dec + self.dec_w + 2 * self.ch

        self.total_rows = (len(self.data) + bpr - 1) // bpr if bpr else 0
        self._update_scrollbars()
        self.viewport().update()

    def _byte_x(self, i):
        return self.x_hex + (i * 3 + i // 8) * self.ch

    def _visible_rows(self):
        return max(1, self.viewport().height() // self.line_h)

    def _update_scrollbars(self):
        vis = self._visible_rows()
        vbar = self.verticalScrollBar()
        vbar.setRange(0, max(0, self.total_rows - vis))
        vbar.setPageStep(vis)
        vbar.setSingleStep(1)
        hbar = self.horizontalScrollBar()
        hbar.setRange(0, max(0, self.content_w - self.viewport().width()))
        hbar.setPageStep(self.viewport().width())
        hbar.setSingleStep(self.ch)

    def resizeEvent(self, ev):
        super().resizeEvent(ev)
        self._update_scrollbars()

    # -- painting ----------------------------------------------------------

    def paintEvent(self, ev):
        p = QPainter(self.viewport())
        p.fillRect(self.viewport().rect(), C_BG)
        p.setFont(self.font())
        xoff = -self.horizontalScrollBar().value()
        top = self.verticalScrollBar().value()
        vis = self._visible_rows() + 1
        as_hex = self.hex_decode
        up = self.unpacker
        bpr = self.bytes_per_row

        for vr in range(vis):
            row = top + vr
            if row >= self.total_rows:
                break
            y = vr * self.line_h
            base = row * bpr
            chunk = self.data[base:base + bpr]

            # offset
            p.setPen(C_OFFSET)
            p.drawText(xoff + self.x_off, y + self.ascent,
                       "%0*X:" % (self.off_chars, base))

            # selection backgrounds for bytes (hex column + ascii column)
            for i in range(len(chunk)):
                gi = base + i
                if gi in self.sel_bytes:
                    bx = xoff + self._byte_x(i)
                    p.fillRect(QRect(bx - self.ch // 4, y,
                                     int(2.5 * self.ch), self.line_h), C_SEL_BYTE)
                    if self.show_ascii:
                        ax = xoff + self.x_ascii + i * self.ch
                        p.fillRect(QRect(ax, y, self.ch, self.line_h), C_SEL_BYTE)

            # search-match backgrounds (hex column + ascii column); current
            # match is filled, other matches are outlined so they read as
            # "found" without being confused with the click-selection color
            row_hi = base + len(chunk) - 1
            for gk, mlo, mhi in self._matches_in(base, row_hi):
                is_cur = (gk == self.search_cur)
                color = C_MATCH_CUR if is_cur else C_MATCH
                for i in range(max(mlo, base) - base, min(mhi, row_hi) - base + 1):
                    bx = xoff + self._byte_x(i)
                    rect = QRect(bx - self.ch // 4, y, int(2.5 * self.ch), self.line_h)
                    if is_cur:
                        p.fillRect(rect, color)
                    else:
                        p.setPen(QPen(color, 2))
                        p.drawRect(rect)
                    if self.show_ascii:
                        ax = xoff + self.x_ascii + i * self.ch
                        arect = QRect(ax, y, self.ch, self.line_h)
                        if is_cur:
                            p.fillRect(arect, color)
                        else:
                            p.setPen(QPen(color, 2))
                            p.drawRect(arect)

            # hex bytes + ascii
            for i, b in enumerate(chunk):
                bx = xoff + self._byte_x(i)
                p.setPen(C_HEX if (i % 2 == 0) else C_HEX_ALT)
                p.drawText(bx, y + self.ascent, "%02X" % b)
                if self.show_ascii:
                    p.setPen(C_ASCII)
                    ch = chr(b) if 32 <= b < 127 else "."
                    p.drawText(xoff + self.x_ascii + i * self.ch, y + self.ascent, ch)

            # decoded samples
            if self.show_decode:
                samples = up.decode_row(self.data, base, bpr)
                sample_base = row * self.samples_per_row
                for j, (bit_off, val) in enumerate(samples):
                    gj = sample_base + j
                    dx = xoff + self.x_dec + j * self.dec_field_w
                    if gj in self.sel_samples:
                        p.fillRect(QRect(dx - self.ch // 4, y,
                                         self.dec_field_w, self.line_h), C_SEL_SAMP)
                    sb0 = base + bit_off // 8
                    sb1 = base + (bit_off + up.bit_width - 1) // 8
                    dec_hits = self._matches_in(sb0, sb1)
                    if dec_hits:
                        gk = dec_hits[0][0]
                        rect = QRect(dx - self.ch // 4, y, self.dec_field_w, self.line_h)
                        if gk == self.search_cur:
                            p.fillRect(rect, C_MATCH_CUR)
                        else:
                            p.setPen(QPen(C_MATCH, 2))
                            p.drawRect(rect)
                    p.setPen(C_DECODE)
                    p.drawText(dx, y + self.ascent, up.format_value(val, as_hex))

        # column separators
        seps = [self.x_hex - self.ch]
        if self.show_decode:
            seps.append(self.x_dec - self.ch)
        p.setPen(QPen(C_GRID))
        for x in seps:
            p.drawLine(xoff + x, 0, xoff + x, self.viewport().height())
        if self.show_ascii:
            p.drawLine(xoff + self.x_ascii - self.ch, 0,
                       xoff + self.x_ascii - self.ch, self.viewport().height())
        p.end()

    # -- hit testing / selection ------------------------------------------

    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        self.setFocus()
        pos = ev.position() if hasattr(ev, "position") else ev.pos()
        rng = self._byte_range_at(pos)
        if rng is None:
            return
        self._drag_anchor = rng
        self._select_byte_range(*rng)
        self.viewport().update()
        self.selectionChanged.emit()

    def mouseMoveEvent(self, ev):
        if self._drag_anchor is None or not (ev.buttons() & Qt.LeftButton):
            return
        pos = ev.position() if hasattr(ev, "position") else ev.pos()
        rng = self._byte_range_at(pos)
        if rng is None:
            return
        lo = min(self._drag_anchor[0], rng[0])
        hi = max(self._drag_anchor[1], rng[1])
        self._select_byte_range(lo, hi)
        self.viewport().update()
        self.selectionChanged.emit()

    def mouseReleaseEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._drag_anchor = None

    def _hex_col_at(self, x):
        for i in range(self.bytes_per_row):
            bx = self._byte_x(i)
            if bx - self.ch // 2 <= x < bx + int(2.5 * self.ch):
                return i
        return None

    def _byte_range_at(self, pos):
        """Map a viewport point to an inclusive (lo, hi) byte range: a single
        byte in the hex/ascii columns, or the byte span of the decoded
        sample under the point. Shared by click and drag selection; a point
        that strays past a column's edge clamps to that column's nearest
        byte rather than missing, so drags stay smooth."""
        if not self.data:
            return None
        x = int(pos.x()) + self.horizontalScrollBar().value()
        y = int(pos.y())
        row = self.verticalScrollBar().value() + y // self.line_h
        row = max(0, min(row, self.total_rows - 1))
        base = row * self.bytes_per_row
        row_len = min(self.bytes_per_row, len(self.data) - base)
        if row_len <= 0:
            return None

        if self.show_decode and x >= self.x_dec:
            samples = self.unpacker.decode_row(self.data, base, self.bytes_per_row)
            if not samples:
                return None
            j = max(0, min(int((x - self.x_dec) // self.dec_field_w), len(samples) - 1))
            bit_off, _ = samples[j]
            W = self.unpacker.bit_width
            b0 = base + bit_off // 8
            b1 = base + (bit_off + W - 1) // 8
            return (b0, min(b1, base + row_len - 1))

        if self.show_ascii and x >= self.x_ascii:
            i = max(0, min(int((x - self.x_ascii) // self.ch), row_len - 1))
            return (base + i, base + i)

        if x >= self.x_hex:
            i = self._hex_col_at(x)
            if i is None:
                i = 0 if x < self._byte_x(0) else row_len - 1
            i = max(0, min(i, row_len - 1))
            return (base + i, base + i)

        return None

    def _select_byte_range(self, lo, hi):
        """Select the contiguous bytes [lo, hi] and every decoded sample
        that overlaps any byte in the range, across all rows it spans."""
        if not self.data:
            return
        lo = max(0, min(int(lo), len(self.data) - 1))
        hi = max(0, min(int(hi), len(self.data) - 1))
        if lo > hi:
            lo, hi = hi, lo
        self.sel_byte = lo
        self.sel_bytes = set(range(lo, hi + 1))
        self.sel_samples = set()
        if self.show_decode:
            bpr = self.bytes_per_row
            W = self.unpacker.bit_width
            for row in range(lo // bpr, hi // bpr + 1):
                base = row * bpr
                samples = self.unpacker.decode_row(self.data, base, bpr)
                for j, (bit_off, _) in enumerate(samples):
                    sb0 = base + bit_off // 8
                    sb1 = base + (bit_off + W - 1) // 8
                    if sb0 <= hi and sb1 >= lo:
                        self.sel_samples.add(row * self.samples_per_row + j)

    def _select_byte(self, gi):
        self._select_byte_range(gi, gi)

    def goto_offset(self, gi):
        """Select byte `gi` and scroll it into view if not already visible.
        Used to keep the hex view in sync with e.g. the image dialog."""
        if not self.data:
            return
        gi = max(0, min(int(gi), len(self.data) - 1))
        self._select_byte(gi)
        row = gi // self.bytes_per_row
        vbar = self.verticalScrollBar()
        vis = self._visible_rows()
        if row < vbar.value() or row >= vbar.value() + vis:
            vbar.setValue(max(0, row - vis // 2))
        self.viewport().update()
        self.selectionChanged.emit()

    # -- search matches ------------------------------------------------

    def set_search_ranges(self, ranges):
        """Install the current search results (sorted (lo, hi) byte ranges)
        for overlay highlighting; clears which one is "current"."""
        self.search_ranges = sorted(ranges)
        self.search_cur = -1
        self.viewport().update()

    def _matches_in(self, lo, hi):
        """search_ranges overlapping byte span [lo, hi], as (index, mlo, mhi)."""
        return [(gk, mlo, mhi) for gk, (mlo, mhi) in enumerate(self.search_ranges)
                if mhi >= lo and mlo <= hi]

    def goto_search(self, index):
        """Select match `index`, scroll it into view, and mark it current."""
        if not (0 <= index < len(self.search_ranges)):
            return
        self.search_cur = index
        lo, hi = self.search_ranges[index]
        self._select_byte_range(lo, hi)
        row = lo // self.bytes_per_row
        vbar = self.verticalScrollBar()
        vis = self._visible_rows()
        if row < vbar.value() or row >= vbar.value() + vis:
            vbar.setValue(max(0, row - vis // 2))
        self.viewport().update()
        self.selectionChanged.emit()

    def selection_info(self):
        """Human-readable status string for the current selection."""
        if self.sel_byte is None:
            return ""
        lo, hi = min(self.sel_bytes), max(self.sel_bytes)
        if lo == hi:
            parts = ["byte 0x%X (%d)" % (lo, lo), "val 0x%02X" % self.data[lo]]
        else:
            parts = ["bytes 0x%X-0x%X (%d)" % (lo, hi, hi - lo + 1),
                     "Ctrl+C to copy"]
        if self.sel_samples:
            j = min(self.sel_samples)
            row = j // self.samples_per_row
            local = j - row * self.samples_per_row
            samples = self.unpacker.decode_row(
                self.data, row * self.bytes_per_row, self.bytes_per_row)
            if local < len(samples):
                _, v = samples[local]
                label = "sample #%d = %d (0x%X)" if lo == hi else "first sample #%d = %d (0x%X)"
                parts.append(label % (j, v, v & ((1 << self.unpacker.bit_width) - 1)))
        return "   ".join(parts)

    # -- clipboard -----------------------------------------------------

    def _selected_chunk(self):
        """(lo, hi, bytes) for the current byte selection, or None."""
        if not self.sel_bytes:
            return None
        lo, hi = min(self.sel_bytes), max(self.sel_bytes)
        return lo, hi, self.data[lo:hi + 1]

    @staticmethod
    def _hex_text(chunk):
        return " ".join("%02X" % b for b in chunk)

    @staticmethod
    def _ascii_text(chunk):
        return "".join(chr(b) if 32 <= b < 127 else "." for b in chunk)

    def _decimal_values(self, lo, hi):
        """Formatted decoded-sample values overlapping byte span [lo, hi]."""
        up = self.unpacker
        bpr = self.bytes_per_row
        vals = []
        for row in range(lo // bpr, hi // bpr + 1):
            base = row * bpr
            for bit_off, val in up.decode_row(self.data, base, bpr):
                sb0 = base + bit_off // 8
                sb1 = base + (bit_off + up.bit_width - 1) // 8
                if sb0 <= hi and sb1 >= lo:
                    vals.append(up.format_value(val, self.hex_decode).strip())
        return vals

    def copy_hex(self):
        """Copy just the selected bytes as hex, e.g. '55 44 33 22'."""
        sel = self._selected_chunk()
        if not sel:
            return
        _, _, chunk = sel
        QApplication.clipboard().setText(self._hex_text(chunk))

    def copy_ascii(self):
        """Copy just the selected bytes rendered as ASCII (dot-substituted)."""
        sel = self._selected_chunk()
        if not sel:
            return
        _, _, chunk = sel
        QApplication.clipboard().setText(self._ascii_text(chunk))

    def copy_decimal(self):
        """Copy just the decoded sample values overlapping the selection."""
        sel = self._selected_chunk()
        if not sel or not self.show_decode:
            return
        lo, hi, _ = sel
        QApplication.clipboard().setText(" ".join(self._decimal_values(lo, hi)))

    def copy_all(self):
        """Copy the selected byte range as an offset/length header plus
        hex, ASCII, and decoded-sample rows, e.g.:
            Offset: 16,  Length: 5, Bits: 9
            Hex:    AA BB CC DD EE
            Ascii:  ....s
            Bits:   85 341 ...
        """
        sel = self._selected_chunk()
        if not sel:
            return
        lo, hi, chunk = sel
        up = self.unpacker
        hex_str = self._hex_text(chunk)
        ascii_str = self._ascii_text(chunk)

        if self.show_decode:
            header = "Offset: %d,  Length: %d, Bits: %d" % (lo, len(chunk), up.bit_width)
            vals = self._decimal_values(lo, hi)
            lines = [header, "%-8s%s" % ("Hex:", hex_str), "%-8s%s" % ("Ascii:", ascii_str),
                     "%-8s%s" % ("Bits:", " ".join(vals))]
        else:
            header = "Offset: %d,  Length: %d" % (lo, len(chunk))
            lines = [header, "%-8s%s" % ("Hex:", hex_str), "%-8s%s" % ("Ascii:", ascii_str)]
        QApplication.clipboard().setText("\n".join(lines))

    def keyPressEvent(self, ev):
        if ev.matches(QKeySequence.Copy):
            self.copy_all()
        else:
            super().keyPressEvent(ev)

    def contextMenuEvent(self, ev):
        if not self.sel_bytes:
            return
        menu = QMenu(self)
        menu.addAction("Copy Hex").triggered.connect(self.copy_hex)
        menu.addAction("Copy Ascii").triggered.connect(self.copy_ascii)
        dec_act = menu.addAction("Copy Decimal")
        dec_act.setEnabled(self.show_decode)
        dec_act.triggered.connect(self.copy_decimal)
        menu.addSeparator()
        all_act = menu.addAction("Copy All")
        all_act.setShortcut(QKeySequence.Copy)
        all_act.triggered.connect(self.copy_all)
        gpos = ev.globalPos() if hasattr(ev, "globalPos") else ev.globalPosition().toPoint()
        getattr(menu, _QT_EXEC)(gpos)


# ---------------------------------------------------------------------------
# Rainbow palette + image dialog
# ---------------------------------------------------------------------------

def rainbow_palette(n=256):
    """Return n (R, G, B) tuples spanning a 7-stop rainbow (no numpy needed)."""
    stops_t = [0.0, 1/6, 2/6, 3/6, 4/6, 5/6, 1.0]
    stops_c = [
        [148, 0, 211], [75, 0, 130], [0, 0, 255],
        [0, 255, 0], [255, 255, 0], [255, 127, 0], [255, 0, 0],
    ]
    out = []
    for i in range(n):
        t = i / max(n - 1, 1)
        for j in range(len(stops_t) - 1):
            if stops_t[j] <= t <= stops_t[j + 1]:
                f = (t - stops_t[j]) / (stops_t[j + 1] - stops_t[j])
                lo, hi = stops_c[j], stops_c[j + 1]
                out.append((int(lo[0] + f * (hi[0] - lo[0])),
                            int(lo[1] + f * (hi[1] - lo[1])),
                            int(lo[2] + f * (hi[2] - lo[2]))))
                break
    return out


class ImageCanvas(QWidget):
    """Displays a QImage scaled to fill the widget while keeping aspect ratio,
    and reports the image pixel under the mouse (click and hover)."""

    hovered = pyqtSignal(int, int)   # image x, y  (-1, -1 when off the image)
    clicked = pyqtSignal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._img = None
        self._src_w = 0            # sample-grid dimensions for coord mapping
        self._src_h = 0
        self._mappable = False     # data image maps to samples; histogram not
        self._disp = QRect()       # rect the image is painted into
        self.setMouseTracking(True)
        self.setMinimumSize(80, 80)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_image(self, img, src_w=0, src_h=0, mappable=False):
        self._img = img
        self._src_w = src_w
        self._src_h = src_h
        self._mappable = bool(mappable) and src_w > 0 and src_h > 0
        self.update()

    def paintEvent(self, ev):
        p = QPainter(self)
        p.fillRect(self.rect(), C_BG)
        if self._img is not None and not self._img.isNull():
            iw, ih = self._img.width(), self._img.height()
            if iw and ih:
                scale = min(self.width() / iw, self.height() / ih)
                dw, dh = max(1, int(iw * scale)), max(1, int(ih * scale))
                dx, dy = (self.width() - dw) // 2, (self.height() - dh) // 2
                self._disp = QRect(dx, dy, dw, dh)
                p.drawImage(self._disp, self._img)
        p.end()

    def _pt(self, ev):
        pos = ev.position().toPoint() if hasattr(ev, "position") else ev.pos()
        return pos

    def _img_xy(self, pos):
        if (not self._mappable or self._disp.isEmpty()
                or not self._disp.contains(pos)):
            return -1, -1
        fx = (pos.x() - self._disp.x()) / self._disp.width()
        fy = (pos.y() - self._disp.y()) / self._disp.height()
        x = min(max(0, int(fx * self._src_w)), self._src_w - 1)
        y = min(max(0, int(fy * self._src_h)), self._src_h - 1)
        return x, y

    def mouseMoveEvent(self, ev):
        x, y = self._img_xy(self._pt(ev))
        self.hovered.emit(x, y)

    def mousePressEvent(self, ev):
        if ev.button() != Qt.LeftButton:
            return
        x, y = self._img_xy(self._pt(ev))
        if x >= 0:
            self.clicked.emit(x, y)


# ---------------------------------------------------------------------------
# Color palette + mixer (adapted from view-grid.py) — the Image dialog's
# "Colors" button opens these in a floating ColorsDialog to edit the
# palette used to render the image.
# ---------------------------------------------------------------------------

class _ColoredHeader(QHeaderView):
    """QHeaderView that paints R/G/B column labels in red/green/blue."""
    _COL_COLORS = {1: QColor(210, 50, 50), 2: QColor(30, 160, 50), 3: QColor(50, 90, 220)}
    _COL_LABELS = {1: "R", 2: "G", 3: "B"}

    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)

    def paintSection(self, painter, rect, logicalIndex):
        super().paintSection(painter, rect, logicalIndex)
        if logicalIndex in self._COL_COLORS:
            painter.save()
            painter.setPen(self._COL_COLORS[logicalIndex])
            painter.drawText(rect, Qt.AlignCenter, self._COL_LABELS[logicalIndex])
            painter.restore()


class ChannelRow(QWidget):
    """Label + slider + decimal spinbox + hex field for one 0-255 channel."""

    valueChanged = pyqtSignal(int)

    def __init__(self, label, parent=None):
        super().__init__(parent)
        self._guard = False

        lbl = QLabel(label)
        lbl.setFixedWidth(16)

        self.slider = QSlider(Qt.Horizontal)
        self.slider.setRange(0, 255)

        self.spin = QSpinBox()
        self.spin.setRange(0, 255)
        self.spin.setFixedWidth(55)
        self.spin.setButtonSymbols(QAbstractSpinBox.NoButtons)

        self.hex = QLineEdit()
        self.hex.setFixedWidth(40)
        self.hex.setMaxLength(2)
        self.hex.setValidator(
            QRegularExpressionValidator(QRegularExpression("[0-9A-Fa-f]{1,2}")))
        self.hex.setPlaceholderText("hex")

        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(lbl)
        h.addWidget(self.slider)
        h.addWidget(self.spin)
        h.addWidget(QLabel("0x"))
        h.addWidget(self.hex)

        self.slider.valueChanged.connect(self._from_slider)
        self.spin.valueChanged.connect(self._from_spin)
        self.hex.editingFinished.connect(self._from_hex)
        self.setValue(0)

    def setValue(self, v):
        v = max(0, min(255, int(v)))
        self._guard = True
        self.slider.setValue(v)
        self.spin.setValue(v)
        self.hex.setText("%02X" % v)
        self._guard = False

    def _from_slider(self, v):
        if not self._guard:
            self.setValue(v)
            self.valueChanged.emit(v)

    def _from_spin(self, v):
        if not self._guard:
            self.setValue(v)
            self.valueChanged.emit(v)

    def _from_hex(self):
        if self._guard:
            return
        try:
            v = int(self.hex.text().strip() or "0", 16)
        except ValueError:
            v = self.spin.value()
        self.setValue(v)
        self.valueChanged.emit(v)


class ColorWheel(QWidget):
    """Hue/saturation wheel. Click or drag to pick H+S (value fixed at 1)."""

    colorPicked = pyqtSignal(QColor)

    def __init__(self, size=180, parent=None):
        super().__init__(parent)
        self._size = size
        self.setFixedSize(size, size)
        self._wheel = self._render_wheel(size)
        self._marker = None

    @staticmethod
    def _render_wheel(size):
        img = QImage(size, size, QImage.Format_ARGB32)
        img.fill(Qt.transparent)
        cx = cy = size / 2.0
        r = size / 2.0 - 1
        for y in range(size):
            for x in range(size):
                dx, dy = x - cx, y - cy
                dist = math.hypot(dx, dy)
                if dist > r:
                    continue
                angle = math.degrees(math.atan2(-dy, dx))
                if angle < 0:
                    angle += 360
                img.setPixelColor(x, y, QColor.fromHsvF(angle / 360.0, dist / r, 1.0))
        return QPixmap.fromImage(img)

    def setColor(self, color):
        h, s, _, _ = color.getHsvF()
        if h < 0:
            h = 0.0
        r = self._size / 2.0 - 1
        cx = cy = self._size / 2.0
        angle = h * 2 * math.pi
        self._marker = (cx + s * r * math.cos(angle), cy - s * r * math.sin(angle))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.drawPixmap(0, 0, self._wheel)
        if self._marker is not None:
            x, y = self._marker
            p.setPen(QPen(Qt.black, 2))
            p.drawEllipse(QPoint(int(x), int(y)), 6, 6)
            p.setPen(QPen(Qt.white, 1))
            p.drawEllipse(QPoint(int(x), int(y)), 6, 6)

    def mousePressEvent(self, event):
        pos = event.position() if hasattr(event, "position") else event.pos()
        self._pick(float(pos.x()), float(pos.y()))

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.LeftButton:
            pos = event.position() if hasattr(event, "position") else event.pos()
            self._pick(float(pos.x()), float(pos.y()))

    def _pick(self, x, y):
        cx = cy = self._size / 2.0
        r = self._size / 2.0 - 1
        dx, dy = x - cx, y - cy
        dist = math.hypot(dx, dy)
        if dist > r:
            dx, dy = dx * r / dist, dy * r / dist
            dist = r
        angle = math.degrees(math.atan2(-dy, dx))
        if angle < 0:
            angle += 360
        self._marker = (cx + dx, cy + dy)
        self.update()
        self.colorPicked.emit(QColor.fromHsvF(angle / 360.0, dist / r, 1.0))


class ColorWheelPanel(QFrame):
    """Self-contained color mixer: hue/sat wheel + RGBA channel sliders."""

    colorChanged = pyqtSignal(QColor)   # emitted on any user-driven color change

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFrameShape(QFrame.StyledPanel)
        vbox = QVBoxLayout(self)
        vbox.setContentsMargins(4, 4, 4, 4)
        vbox.setSpacing(4)

        self.wheel = ColorWheel(size=180)
        vbox.addWidget(self.wheel, alignment=Qt.AlignCenter)

        self.r_row = ChannelRow("R")
        self.g_row = ChannelRow("G")
        self.b_row = ChannelRow("B")
        self.a_row = ChannelRow("A")
        for ch in (self.r_row, self.g_row, self.b_row, self.a_row):
            vbox.addWidget(ch)
        vbox.addStretch()

        self._color = QColor(255, 0, 0, 255)
        self._guard = False
        self.wheel.colorPicked.connect(self._from_wheel)
        self.r_row.valueChanged.connect(self._from_channels)
        self.g_row.valueChanged.connect(self._from_channels)
        self.b_row.valueChanged.connect(self._from_channels)
        self.a_row.valueChanged.connect(self._from_channels)
        self._apply(self._color, "init")

    def _apply(self, color, source):
        self._color = QColor(color)
        self._guard = True
        if source != "channels":
            self.r_row.setValue(color.red())
            self.g_row.setValue(color.green())
            self.b_row.setValue(color.blue())
            self.a_row.setValue(color.alpha())
        if source != "wheel":
            self.wheel.setColor(color)
        self._guard = False
        if source not in ("init", "external"):
            self.colorChanged.emit(self._color)

    def set_color(self, color):
        """Update displayed color without emitting colorChanged (no feedback loop)."""
        self._apply(color, "external")

    def _from_wheel(self, c):
        if not self._guard:
            c.setAlpha(self._color.alpha())
            self._apply(c, "wheel")

    def _from_channels(self, _):
        if not self._guard:
            self._apply(
                QColor(self.r_row.spin.value(), self.g_row.spin.value(),
                       self.b_row.spin.value(), self.a_row.spin.value()),
                "channels")


class PaletteTable(QTableWidget):
    """Editable table of [R, G, B, A] palette entries, one row per color."""

    rowSelected = pyqtSignal(list)   # [R, G, B, A] of the clicked/selected row

    def __init__(self, parent=None):
        super().__init__(0, 6, parent)
        self.setHorizontalHeaderLabels(["#", "R", "G", "B", "A", "Color"])
        self.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.setEditTriggers(QAbstractItemView.DoubleClicked)
        hdr = _ColoredHeader(self)
        self.setHorizontalHeader(hdr)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        # Fixed width = exactly 4 digit characters wide (0-255 only needs 3)
        _digit_w = self.fontMetrics().horizontalAdvance("0000") + 8
        for col in (1, 2, 3, 4):
            hdr.setSectionResizeMode(col, QHeaderView.Fixed)
            self.setColumnWidth(col, _digit_w)
        hdr.setSectionResizeMode(5, QHeaderView.Fixed)
        self.setColumnWidth(5, 38)
        self.verticalHeader().setVisible(False)
        self.itemSelectionChanged.connect(self._on_selection_changed)

    def _on_selection_changed(self):
        row = self.currentRow()
        if row < 0:
            return
        rgba = self._get_row_rgba(row)
        if rgba:
            self.rowSelected.emit(rgba)

    def _get_row_rgba(self, row):
        try:
            return [int(self.item(row, c).text()) for c in (1, 2, 3, 4)]
        except (ValueError, AttributeError):
            return None

    def load_palette(self, palette):
        self.blockSignals(True)
        self.setRowCount(0)
        for i, entry in enumerate(palette):
            r, g, b = entry[0], entry[1], entry[2]
            a = entry[3] if len(entry) > 3 else 255
            self.insertRow(i)
            num = QTableWidgetItem(str(i))
            num.setFlags(num.flags() & ~Qt.ItemIsEditable)
            self.setItem(i, 0, num)
            self.setItem(i, 1, QTableWidgetItem(str(r)))
            self.setItem(i, 2, QTableWidgetItem(str(g)))
            self.setItem(i, 3, QTableWidgetItem(str(b)))
            self.setItem(i, 4, QTableWidgetItem(str(a)))
            self._put_swatch(i, r, g, b, a)
            self.setRowHeight(i, 22)
        self.blockSignals(False)

    def _put_swatch(self, row, r, g, b, a):
        lbl = QLabel()
        lbl.setFixedSize(30, 18)
        pm = QPixmap(30, 18)
        pm.fill(QColor(r, g, b, a))
        lbl.setPixmap(pm)
        lbl.setAlignment(Qt.AlignCenter)
        self.setCellWidget(row, 5, lbl)

    def refresh_swatch(self, row):
        try:
            r = max(0, min(255, int(self.item(row, 1).text())))
            g = max(0, min(255, int(self.item(row, 2).text())))
            b = max(0, min(255, int(self.item(row, 3).text())))
            a = max(0, min(255, int(self.item(row, 4).text())))
        except (ValueError, AttributeError, TypeError):
            return None
        self._put_swatch(row, r, g, b, a)
        return [r, g, b, a]

    def get_palette(self):
        out = []
        for row in range(self.rowCount()):
            try:
                out.append([int(self.item(row, c).text()) for c in (1, 2, 3, 4)])
            except (ValueError, AttributeError):
                out.append([0, 0, 0, 255])
        return out


class ColorsDialog(QDialog):
    """Palette table + hue/sat color mixer.

    Edits (typed into the table or picked in the mixer) update the owning
    ImageDialog's render palette and trigger a redraw immediately."""

    def __init__(self, image_dialog, parent=None):
        super().__init__(parent)
        self.image_dialog = image_dialog
        self.setWindowTitle("Colors")
        self.resize(560, 480)

        lay = QHBoxLayout(self)

        self.table = PaletteTable()
        self.table.load_palette(image_dialog._palette)
        self.table.rowSelected.connect(self._on_row_selected)
        self.table.itemChanged.connect(self._on_item_changed)
        lay.addWidget(self.table, 1)

        self.mixer = ColorWheelPanel()
        self.mixer.colorChanged.connect(self._on_mixer_changed)
        lay.addWidget(self.mixer)

        if self.table.rowCount():
            self.table.selectRow(0)

    def _on_row_selected(self, rgba):
        r, g, b, a = rgba
        self.mixer.set_color(QColor(r, g, b, a))

    def _on_item_changed(self, item):
        if self.table.refresh_swatch(item.row()) is not None:
            self._apply_palette()

    def _on_mixer_changed(self, color):
        row = self.table.currentRow()
        if row < 0:
            return
        self.table.blockSignals(True)
        self.table.item(row, 1).setText(str(color.red()))
        self.table.item(row, 2).setText(str(color.green()))
        self.table.item(row, 3).setText(str(color.blue()))
        self.table.item(row, 4).setText(str(color.alpha()))
        self.table._put_swatch(row, color.red(), color.green(), color.blue(), color.alpha())
        self.table.blockSignals(False)
        self._apply_palette()

    def _apply_palette(self):
        self.image_dialog.set_palette(self.table.get_palette())

    def closeEvent(self, ev):
        if self.image_dialog._colors_dialog is self:
            self.image_dialog._colors_dialog = None
        super().closeEvent(ev)


class ImageDialog(QDialog):
    """Render a W x H block of decoded samples as an 8-bit indexed PNG image."""

    def __init__(self, view, parent=None, owner=None):
        super().__init__(parent)
        self.view = view
        self.owner = owner            # MainWindow: holds remembered settings
        self.resize(560, 620)
        self._palette = rainbow_palette(256)
        self._buf = None   # keep QImage backing bytes alive
        self._img = None
        self._colors_dialog = None   # the floating palette/mixer dialog, if open

        # Remembered defaults (persist across dialogs while the program runs)
        s = owner.img_settings if owner is not None else {}
        def_w = int(s.get("width", 64))
        def_h = int(s.get("height", 64))
        def_skip = int(s.get("skip", 0))
        def_auto = bool(s.get("autoscale", False))
        def_single = bool(s.get("single", False))

        lay = QVBoxLayout(self)
        row1 = QHBoxLayout()
        row2 = QHBoxLayout()
        iv = QIntValidator(1, 100000, self)
        ov = QIntValidator(0, 1 << 30, self)

        def field(target, label, validator, value):
            target.addWidget(QLabel(label))
            e = QLineEdit(str(value))
            e.setValidator(validator)
            e.setFixedWidth(80)
            target.addWidget(e)
            return e

        # Row 1: geometry / source
        self.w_edit = field(row1, "Width:", iv, def_w)
        self.h_edit = field(row1, "Height:", iv, def_h)
        off = view.sel_byte if view.sel_byte is not None else 0
        self.off_edit = field(row1, "Offset:", ov, off)
        self.skip_edit = field(row1, "Skip:", ov, def_skip)
        self.skip_edit.setToolTip(
            "Samples skipped between kept values (stride = skip + 1). 0 = consecutive.")
        row1.addStretch(1)
        lay.addLayout(row1)

        # Row 2: options / actions
        self.autoscale_cb = QCheckBox("Auto-scale")
        self.autoscale_cb.setToolTip(
            "Scale colors to the window's min/max instead of the full bit range")
        self.autoscale_cb.setChecked(def_auto)
        self.autoscale_cb.stateChanged.connect(self.draw)
        row2.addWidget(self.autoscale_cb)

        self.single_cb = QCheckBox("Single Viewer")
        self.single_cb.setToolTip(
            "Reuse this one image window: pressing Image again re-points it at "
            "the current selection and redraws instead of opening a new window.")
        self.single_cb.setChecked(def_single)
        self.single_cb.stateChanged.connect(self._on_single_toggled)
        row2.addWidget(self.single_cb)

        draw = QPushButton("Draw")
        draw.clicked.connect(self.draw)
        row2.addWidget(draw)

        self.prev_btn = QPushButton("◀")
        self.prev_btn.setToolTip(
            "Previous: step the offset back by one image and draw the block "
            "just before the current one.")
        self.prev_btn.clicked.connect(self.draw_prev)
        row2.addWidget(self.prev_btn)

        self.next_btn = QPushButton("▶")
        self.next_btn.setToolTip(
            "Next: advance the offset to where the current image ended and "
            "draw the following block.")
        self.next_btn.clicked.connect(self.draw_next)
        row2.addWidget(self.next_btn)

        self.pos_lbl = QLabel("0 of 0")
        self.pos_lbl.setToolTip(
            "Current image chunk position of the total whole chunks in the "
            "file (partial trailing chunk excluded).")
        row2.addWidget(self.pos_lbl)
        row2.addStretch(1)
        lay.addLayout(row2)

        self._last_start = None   # block-aligned start of the last drawn image
        self._last_end = None     # byte just past the last drawn image

        # Remember changes to width/height/skip while the program runs
        self.w_edit.textChanged.connect(self._save_settings)
        self.h_edit.textChanged.connect(self._save_settings)
        self.skip_edit.textChanged.connect(self._save_settings)

        self.info = QLabel("")
        lay.addWidget(self.info)

        self.canvas = ImageCanvas()
        self.canvas.hovered.connect(self._on_hover)
        self.canvas.clicked.connect(self._on_click)
        lay.addWidget(self.canvas, 1)

        # Pixel readout (updated on click), under the image / above the buttons
        self.pixel_lbl = QLabel("Click the image to inspect a pixel.")
        lay.addWidget(self.pixel_lbl)

        # Current data-image context for pixel -> offset/value mapping
        self._px_w = self._px_h = self._px_start = self._px_skip = 0
        self._px_values = None

        bottom = QHBoxLayout()
        self.hist_cb = QCheckBox("Histogram")
        self.hist_cb.setToolTip(
            "Show a histogram of the decoded sample values instead of the image.")
        self.hist_cb.stateChanged.connect(self.draw)
        bottom.addWidget(self.hist_cb, 1)

        self.colors_btn = QPushButton("Colors")
        self.colors_btn.setToolTip(
            "Open the palette table and color mixer used to render the image.")
        self.colors_btn.clicked.connect(self._on_colors)
        bottom.addWidget(self.colors_btn)

        save = QPushButton("Save PNG…")
        save.setStyleSheet("padding-left: 6px; padding-right: 6px;")
        save.clicked.connect(self.save_png)
        bottom.addWidget(save)
        lay.addLayout(bottom)

        self._update_title()
        self.draw()

    # -- single-viewer / remembered-settings plumbing ---------------------

    def _file_label(self):
        path = getattr(self.owner, "_path", None) if self.owner is not None else None
        if not path:
            return "(no file)"
        name = _display_name(path)
        return name if len(name) <= 40 else name[:37] + "…"

    def _update_title(self):
        self.setWindowTitle("Image of %s" % self._file_label())

    def set_offset(self, offset):
        self.off_edit.setText(str(int(offset)))

    def _save_settings(self, *_):
        if self.owner is None:
            return
        try:
            w = int(self.w_edit.text() or 0)
            h = int(self.h_edit.text() or 0)
            skip = int(self.skip_edit.text() or 0)
        except ValueError:
            return
        s = self.owner.img_settings
        if w > 0:
            s["width"] = w
        if h > 0:
            s["height"] = h
        s["skip"] = max(0, skip)
        s["autoscale"] = self.autoscale_cb.isChecked()
        s["single"] = self.single_cb.isChecked()

    def _on_single_toggled(self, *_):
        if self.owner is not None:
            self.owner.register_single_dialog(
                self if self.single_cb.isChecked() else None)
        self._save_settings()

    def closeEvent(self, ev):
        if self.owner is not None and self.owner._img_dialog is self:
            self.owner.register_single_dialog(None)
        if self._colors_dialog is not None:
            self._colors_dialog.close()
        super().closeEvent(ev)

    def _on_colors(self):
        if self._colors_dialog is None:
            self._colors_dialog = ColorsDialog(self, self)
        self._colors_dialog.show()
        self._colors_dialog.raise_()
        self._colors_dialog.activateWindow()

    def set_palette(self, palette):
        """Install a new render palette (from the Colors dialog) and redraw."""
        self._palette = palette
        self.draw()

    def _make_image(self, w, h, offset, autoscale, skip=0):
        up = self.view.unpacker
        data = self.view.data
        values, start, end = up.decode_samples(data, offset, w * h, skip=skip)
        mask = (1 << up.bit_width) - 1
        n = len(values)
        if autoscale and n:
            vmin, vmax = min(values), max(values)
            span = (vmax - vmin) or 1
        else:
            vmin, vmax, span = 0, mask, (mask or 1)
        bpl = (w + 3) & ~3   # scanlines are 4-byte aligned
        buf = bytearray(bpl * h)
        for i in range(min(n, w * h)):
            v = values[i] if autoscale else (values[i] & mask)
            idx = (v - vmin) * 255 // span
            buf[(i // w) * bpl + (i % w)] = 0 if idx < 0 else (255 if idx > 255 else idx)
        img = QImage(bytes(buf), w, h, bpl, QImage.Format_Indexed8)
        img.setColorTable([QColor(int(e[0]), int(e[1]), int(e[2])).rgb() for e in self._palette])
        return img, buf, start, n, vmin, vmax, end, values

    def _make_histogram(self, values):
        """Histogram of the decoded values. Uses matplotlib if present,
        otherwise a simple QPainter fallback. Returns QImage/QPixmap or None."""
        if not values:
            return None
        vmin, vmax = min(values), max(values)
        try:
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_agg import FigureCanvasAgg
        except ImportError:
            return self._histogram_qpainter(values, vmin, vmax)
        fig = Figure(figsize=(5.12, 4.0), dpi=100)
        canvas = FigureCanvasAgg(fig)
        ax = fig.add_subplot(111)
        if IS_DARK:
            fig.patch.set_facecolor("#202124")
            ax.set_facecolor("#202124")
            ax.tick_params(colors="#d0d0d0")
            for label in ax.get_xticklabels() + ax.get_yticklabels():
                label.set_color("#d0d0d0")
            ax.xaxis.label.set_color("#d0d0d0")
            ax.yaxis.label.set_color("#d0d0d0")
            ax.title.set_color("#d0d0d0")
            for spine in ax.spines.values():
                spine.set_color("#505050")
            bar_color = "#6fa8dc"
        else:
            bar_color = "steelblue"
        ax.hist(values, bins=256, color=bar_color, edgecolor='none')
        ax.set_xlabel('Value')
        ax.set_ylabel('Count')
        ax.set_title('n=%d  [%g, %g]' % (len(values), vmin, vmax))
        fig.tight_layout()
        canvas.draw()
        buf = canvas.buffer_rgba()
        w, h = canvas.get_width_height()
        qi = QImage(bytes(buf), w, h, w * 4, QImage.Format_RGBA8888)
        return qi.copy()

    def _histogram_qpainter(self, values, vmin, vmax):
        """Dependency-free 256-bin bar histogram drawn onto a QPixmap."""
        W, H, bins = 512, 400, 256
        ml, mr, mt, mb = 55, 12, 26, 40
        span = (vmax - vmin) or 1
        counts = [0] * bins
        for v in values:
            b = (v - vmin) * (bins - 1) // span
            counts[0 if b < 0 else (bins - 1 if b >= bins else b)] += 1
        peak = max(counts) or 1
        plot_w, plot_h = W - ml - mr, H - mt - mb

        pm = QPixmap(W, H)
        pm.fill(C_BG)
        p = QPainter(pm)
        bar = QColor(100, 160, 220) if IS_DARK else QColor(70, 130, 180)   # steelblue
        for i, c in enumerate(counts):
            bh = c * plot_h // peak
            x0 = ml + i * plot_w // bins
            x1 = ml + (i + 1) * plot_w // bins
            if bh:
                p.fillRect(x0, H - mb - bh, max(1, x1 - x0), bh, bar)
        p.setPen(C_HEX)
        p.drawLine(ml, mt, ml, H - mb)              # y axis
        p.drawLine(ml, H - mb, W - mr, H - mb)      # x axis
        p.drawText(ml, mt - 8,
                   "n=%d  [%g, %g]   Value →  (Count ↑)"
                   % (len(values), vmin, vmax))
        p.end()
        return pm

    def draw(self):
        try:
            w = int(self.w_edit.text() or 0)
            h = int(self.h_edit.text() or 0)
            offset = int(self.off_edit.text() or 0)
            skip = max(0, int(self.skip_edit.text() or 0))
        except ValueError:
            return
        if w <= 0 or h <= 0 or not self.view.data:
            self.info.setText("Enter width, height (>0) and load a file.")
            return
        self._update_title()
        self._save_settings()
        autoscale = self.autoscale_cb.isChecked()
        img, buf, start, n, vmin, vmax, end, values = self._make_image(
            w, h, offset, autoscale, skip=skip)
        self._img = img
        self._buf = buf   # must outlive the QImage
        self._last_start = start   # block-aligned start of this image
        self._last_end = end       # where the next image should begin

        # Save context for pixel -> offset/value mapping
        self._px_w, self._px_h = w, h
        self._px_start, self._px_skip = start, skip
        self._px_values = values

        # Chunk position "n of nn" (whole chunks only, partial tail ignored)
        span = self.view.unpacker.sample_span(w * h, skip)
        total = len(self.view.data) // span if span else 0
        pos = (start // span + 1) if span else 0
        self.pos_lbl.setText("%d of %d" % (min(pos, total) if total else 0, total))
        self.info.setText(
            "%d x %d = %d samples   from byte 0x%X (%d)   skip %d   got %d   next 0x%X   range %d..%d%s"
            % (w, h, w * h, start, start, skip, n, end, vmin, vmax,
               "  (auto)" if autoscale else ""))

        if self.hist_cb.isChecked():
            hist = self._make_histogram(values)
            if hist is not None:
                self._img = hist   # save the histogram, not the data image
                qi = hist if isinstance(hist, QImage) else hist.toImage()
                self.canvas.set_image(qi, mappable=False)   # not pixel-mapped
                return
            self.info.setText("No values to histogram.")

        # The canvas scales the image to fill the viewer, keeping aspect ratio
        self.canvas.set_image(img, src_w=w, src_h=h, mappable=True)

    def _pixel_at(self, x, y):
        """Return (byte_offset, value) for image pixel (x, y), or None."""
        if (self._px_values is None or x < 0 or y < 0
                or x >= self._px_w or y >= self._px_h):
            return None
        i = y * self._px_w + x
        if i >= len(self._px_values):
            return None
        raw_index = i * (self._px_skip + 1)
        off = self.view.unpacker.sample_byte_offset(self._px_start, raw_index)
        return off, self._px_values[i]

    def _on_click(self, x, y):
        hit = self._pixel_at(x, y)
        if hit is None:
            return
        off, val = hit
        mask = (1 << self.view.unpacker.bit_width) - 1
        self.pixel_lbl.setText(
            "x=%d  y=%d     offset 0x%X (%d)     value %d (0x%X)"
            % (x, y, off, off, val, val & mask))

    def _on_hover(self, x, y):
        hit = self._pixel_at(x, y)
        if hit is None:
            QToolTip.hideText()
            return
        _, val = hit
        mask = (1 << self.view.unpacker.bit_width) - 1
        QToolTip.showText(QCursor.pos(),
                          "x=%d y=%d  val=%d (0x%X)" % (x, y, val, val & mask),
                          self.canvas)

    def draw_next(self):
        """Move the offset to where the last image ended and draw again."""
        if self._last_end is None:
            self.draw()
            return
        if self._last_end >= len(self.view.data):
            self.info.setText("End of data — no more samples.")
            return
        self.set_offset(self._last_end)
        self.draw()
        self._sync_hex_view()

    def draw_prev(self):
        """Step the offset back by one image's span and draw the block before."""
        if self._last_start is None or self._last_end is None:
            self.draw()
            return
        if self._last_start <= 0:
            self.info.setText("Start of data — nothing before offset 0.")
            return
        span = max(1, self._last_end - self._last_start)
        self.set_offset(max(0, self._last_start - span))
        self.draw()
        self._sync_hex_view()

    def _sync_hex_view(self):
        """When 'Single Viewer' is on, keep the main hex view's scroll and
        selection following the offset used to draw the current image."""
        if self.single_cb.isChecked() and self._last_start is not None:
            self.view.goto_offset(self._last_start)

    def save_png(self):
        if self._img is None:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Save PNG", "image.png",
                                              "PNG (*.png)")
        if path:
            self._img.save(path, "PNG")


# ---------------------------------------------------------------------------
# About dialog
# ---------------------------------------------------------------------------

class AboutDialog(QDialog):
    """About box for bit-viewer (modeled on the color-picker one)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("About bit-viewer")
        self.setModal(True)
        self.setFixedWidth(440)

        def bold(text):
            lbl = QLabel(text)
            f = lbl.font(); f.setBold(True); lbl.setFont(f)
            return lbl

        root = QVBoxLayout(self)
        root.setSpacing(10)
        root.setContentsMargins(16, 16, 16, 16)

        header = QHBoxLayout()
        icon_lbl = QLabel()
        icon_lbl.setPixmap(app_icon().pixmap(48, 48))
        header.addWidget(icon_lbl)

        name_font = QFont()
        name_font.setPointSize(15)
        name_font.setBold(True)
        name_lbl = QLabel("bit-viewer")
        name_lbl.setFont(name_font)
        header.addWidget(name_lbl)
        header.addStretch(1)
        root.addLayout(header)

        desc = QLabel(
            "%s  —  Hex viewer for binary data with a configurable "
            "bit-packing decode pane (continuous, grouped, or native "
            "samples) and a rainbow image preview." % VERSION)
        desc.setWordWrap(True)
        root.addWidget(desc)

        root.addSpacing(4)

        form = QFormLayout()
        form.setSpacing(5)
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.addRow(bold("Author:"), QLabel("Dennis Lang"))
        form.addRow(bold("Built:"), QLabel(_build_date()))
        form.addRow(QLabel(""), QLabel("Created by LanDen Labs (2026)"))

        link = QLabel('<a href="https://landenlabs.com">https://landenlabs.com</a>')
        link.setOpenExternalLinks(True)
        form.addRow(bold("Web:"), link)

        root.addLayout(form)
        root.addSpacing(6)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)


# ---------------------------------------------------------------------------
# Collapsible toolbar group
# ---------------------------------------------------------------------------

class CollapsibleGroup(QWidget):
    """A named toolbar section that starts collapsed to just its name and
    expands to show its controls. The group name doubles as the label for
    the group's first control, so an expanded group reads the same as a
    plain label + widget run (e.g. "Bits: [9]")."""

    def __init__(self, name, parent=None):
        super().__init__(parent)
        self._name = name
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        self.toggle = QToolButton()
        self.toggle.setAutoRaise(True)
        self.toggle.setCheckable(True)
        self.toggle.setToolTip("Show/hide the %s controls" % name)
        self.toggle.clicked.connect(self._on_clicked)
        lay.addWidget(self.toggle)

        self.content = QWidget()
        self._content_lay = QHBoxLayout(self.content)
        self._content_lay.setContentsMargins(0, 0, 0, 0)
        self._content_lay.setSpacing(6)
        lay.addWidget(self.content)

        self._set_expanded(False)

    def add_widget(self, w):
        self._content_lay.addWidget(w)
        return w

    def add_label(self, text):
        return self.add_widget(QLabel(text))

    def _on_clicked(self):
        self._set_expanded(self.toggle.isChecked())

    def _set_expanded(self, on):
        self.toggle.setChecked(on)
        self.toggle.setText("%s %s%s" % ("▼" if on else "▶",
                                         self._name, ":" if on else ""))
        self.content.setVisible(on)


class SearchHelpDialog(QDialog):
    """Cheat sheet for the search bar's literal and regex syntax."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Search Help")
        self.setModal(True)
        self.setFixedWidth(480)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 16, 16, 16)
        root.setSpacing(8)

        html = (
            "<p><b>Hex</b> &mdash; literal: space-separated byte values, e.g. "
            "<code>3F 4F 5F</code> (an unspaced run like <code>3F4F5F</code> "
            "also works). Regex: matched against a canonical "
            "<code>\"XX XX XX ...\"</code> string (2 hex digits per byte, "
            "single-space separated) &mdash; so <code>.</code> spans one hex "
            "digit and a byte boundary is a space. Examples: "
            "<code>(3F|4F|5F){1,3}</code>, <code>3F .* 4F</code>.</p>"

            "<p><b>Ascii</b> &mdash; matched against the text shown in the "
            "ASCII column (non-printable bytes render as <code>.</code>). "
            "Literal is a plain substring match; Regex is a standard Python "
            "regex over that text.</p>"

            "<p><b>Dec</b> &mdash; matched against the <i>decoded sample "
            "values</i> in the right-hand pane (not raw bytes), using the "
            "current bit-width/mode settings. Literal: space or comma "
            "separated integers, e.g. <code>16 32 48</code>. Regex: matched "
            "against a <code>\"v v v ...\"</code> string of the formatted "
            "values, e.g. <code>1[0-9]{2}</code>.</p>"

            "<p>Enter runs the search (or advances to the next match if the "
            "query hasn't changed). <code>|&lt;</code> <code>&lt;</code> "
            "<code>&gt;</code> <code>&gt;|</code> jump to the first / "
            "previous / next / last match.</p>"
        )
        lbl = QLabel(html)
        lbl.setWordWrap(True)
        root.addWidget(lbl)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        close_btn = QPushButton("Close")
        close_btn.setDefault(True)
        close_btn.clicked.connect(self.accept)
        btn_row.addWidget(close_btn)
        root.addLayout(btn_row)


class _SearchEdit(QLineEdit):
    """QLineEdit that also reports Escape, so the search bar can close on it."""

    escapePressed = pyqtSignal()

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Escape:
            self.escapePressed.emit()
        else:
            super().keyPressEvent(ev)


class SearchBar(QWidget):
    """One-row find bar: Hex/Ascii/Dec target toggle, query field, Regex
    checkbox, VCR-style match navigation, and a Help button. Search runs on
    Enter or a nav click, not per keystroke, so scanning a large buffer
    doesn't stall typing."""

    closed = pyqtSignal()
    resultsChanged = pyqtSignal()

    _HINTS = {
        ("hex", False): "3F 4F 5F",
        ("hex", True): "(3F|4F){1,3}   or   3F .* 4F",
        ("ascii", False): "login",
        ("ascii", True): "log.*fail",
        ("dec", False): "16 32 48",
        ("dec", True): "1[0-9]{2}",
    }

    def __init__(self, view, parent=None):
        super().__init__(parent)
        self.view = view
        self.target = "hex"
        self.ranges = []
        self.cur = -1
        self._searched = False
        self._error = None

        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        def toggle(text, color):
            b = QToolButton()
            b.setText(text)
            b.setCheckable(True)
            b.setAutoRaise(True)
            b.setStyleSheet(
                "QToolButton { border-bottom: 3px solid %s; padding: 3px 8px; }"
                "QToolButton:checked { font-weight: bold; }" % color)
            return b

        self.hex_btn = toggle("Hex", "#5b7fd1")
        self.ascii_btn = toggle("Ascii", "#3a9d3a")
        self.dec_btn = toggle("Dec", "#c0392b")
        self.hex_btn.setChecked(True)
        self._target_group = QButtonGroup(self)
        self._target_group.setExclusive(True)
        for b in (self.hex_btn, self.ascii_btn, self.dec_btn):
            self._target_group.addButton(b)
            lay.addWidget(b)
        self._target_group.buttonClicked.connect(self._on_target_changed)

        self.edit = _SearchEdit()
        self.edit.returnPressed.connect(self._on_return)
        self.edit.textEdited.connect(self._on_text_edited)
        self.edit.escapePressed.connect(self.closed.emit)
        lay.addWidget(self.edit, 1)

        self.regex_cb = QCheckBox("Regex")
        self.regex_cb.stateChanged.connect(self._on_regex_toggled)
        lay.addWidget(self.regex_cb)

        def nav(text, tip):
            b = QToolButton()
            b.setText(text)
            b.setToolTip(tip)
            b.setAutoRaise(True)
            lay.addWidget(b)
            return b

        self.first_btn = nav("|<", "First match")
        self.prev_btn = nav("<", "Previous match")
        self.next_btn = nav(">", "Next match")
        self.last_btn = nav(">|", "Last match")
        self.first_btn.clicked.connect(lambda: self._go(0))
        self.prev_btn.clicked.connect(lambda: self._go(self.cur - 1))
        self.next_btn.clicked.connect(lambda: self._go(self.cur + 1))
        self.last_btn.clicked.connect(lambda: self._go(-1))

        self.count_lbl = QLabel("")
        self.count_lbl.setMinimumWidth(80)
        lay.addWidget(self.count_lbl)

        self.help_btn = QToolButton()
        self.help_btn.setText("Help")
        self.help_btn.setAutoRaise(True)
        self.help_btn.setToolTip("Search syntax and examples")
        self.help_btn.clicked.connect(self._on_help)
        lay.addWidget(self.help_btn)

        close_btn = QToolButton()
        close_btn.setText("✕")
        close_btn.setAutoRaise(True)
        close_btn.setToolTip("Close search (Esc)")
        close_btn.clicked.connect(self.closed.emit)
        lay.addWidget(close_btn)

        self._update_hint()
        self._update_count()

    def showEvent(self, ev):
        super().showEvent(ev)
        self.edit.setFocus()
        self.edit.selectAll()

    def set_ascii_available(self, on):
        """Hide the Ascii toggle when the ASCII column itself is hidden;
        bounce off Hex if Ascii was the active target."""
        self.ascii_btn.setVisible(on)
        if not on and self.target == "ascii":
            self.hex_btn.setChecked(True)
            self._on_target_changed(self.hex_btn)

    def set_dec_available(self, on):
        """Hide the Dec toggle when the decoded-values column itself is
        hidden (bits == 0); bounce off Hex if Dec was the active target."""
        self.dec_btn.setVisible(on)
        if not on and self.target == "dec":
            self.hex_btn.setChecked(True)
            self._on_target_changed(self.hex_btn)

    def reset(self):
        """Called when a new file is loaded — old byte-offset matches no
        longer apply."""
        self._clear_results()

    def status_text(self):
        return self.count_lbl.text()

    # -- internals -----------------------------------------------------

    def _on_target_changed(self, button):
        self.target = {self.hex_btn: "hex", self.ascii_btn: "ascii",
                        self.dec_btn: "dec"}[button]
        self._update_hint()
        self._clear_results()

    def _on_regex_toggled(self, *_):
        self._update_hint()
        self._clear_results()

    def _on_text_edited(self, *_):
        self._clear_results()

    def _update_hint(self):
        self.edit.setPlaceholderText(self._HINTS[(self.target, self.regex_cb.isChecked())])

    def _clear_results(self):
        self.ranges = []
        self.cur = -1
        self._searched = False
        self._error = None
        self.view.set_search_ranges([])
        self._update_count()
        self.resultsChanged.emit()

    def _run_search(self):
        data = self.view.data
        query = self.edit.text()
        use_regex = self.regex_cb.isChecked()
        self.ranges = []
        self._error = None
        if data and query:
            try:
                if self.target == "hex":
                    self.ranges = search_hex(data, query, use_regex)
                elif self.target == "ascii":
                    self.ranges = search_ascii(data, query, use_regex)
                else:
                    self.ranges = search_decimal(data, self.view.unpacker, query, use_regex)
            except (ValueError, re.error) as e:
                self._error = str(e)
        self.cur = -1
        self._searched = True
        self.view.set_search_ranges(self.ranges)
        self._update_count()
        self.resultsChanged.emit()

    def _on_return(self):
        self._go(0 if self.cur < 0 else self.cur + 1)

    def _go(self, index):
        if not self.ranges:
            self._run_search()
        if not self.ranges:
            return
        self.cur = index % len(self.ranges)
        self.view.goto_search(self.cur)
        self._update_count()
        self.resultsChanged.emit()

    def _update_count(self):
        if not self.edit.text():
            text = ""
        elif self._error:
            text = "Error: %s" % self._error
        elif not self._searched:
            text = ""
        elif not self.ranges:
            text = "0 matches"
        else:
            text = "%d of %d" % ((self.cur + 1) if self.cur >= 0 else 1, len(self.ranges))
        self.count_lbl.setText(text)
        enabled = bool(self.ranges)
        for b in (self.first_btn, self.prev_btn, self.next_btn, self.last_btn):
            b.setEnabled(enabled)

    def _on_help(self):
        getattr(SearchHelpDialog(self), _QT_EXEC)()


# ---------------------------------------------------------------------------
# Main window
# ---------------------------------------------------------------------------

class MainWindow(QMainWindow):
    def __init__(self, initial_path=None, mode='continuous', bit_width=9,
                 group_bytes=3, samples_per_group=2, bit_order='msb',
                 signed=False, target_bytes=16):
        super().__init__()
        self.setWindowTitle("bit-viewer %s" % VERSION)
        self.setWindowIcon(app_icon())
        self.resize(1100, 720)

        self.view = HexView()
        self.view.target_bytes = target_bytes
        self.view.selectionChanged.connect(self._update_status)

        self._path = None            # path of the loaded file, if any

        # Remembered image-dialog settings (persist while the program runs)
        self.img_settings = {"width": 64, "height": 64, "skip": 0,
                             "autoscale": False, "single": False}
        self._img_dialog = None      # the live single-viewer dialog, if any

        ctrl = self._build_controls(mode, bit_width, group_bytes,
                                     samples_per_group, bit_order, signed,
                                     target_bytes)

        self.search_bar = SearchBar(self.view)
        self.search_bar.setVisible(False)
        self.search_bar.closed.connect(self._on_search_closed)
        self.search_bar.resultsChanged.connect(self._update_status)

        central = QWidget()
        lay = QVBoxLayout(central)
        lay.setContentsMargins(6, 6, 6, 6)
        lay.addWidget(ctrl)
        lay.addWidget(self.search_bar)
        lay.addWidget(self.view, 1)
        self.setCentralWidget(central)

        self._search_shortcut = QShortcut(QKeySequence("Ctrl+F"), self)
        self._search_shortcut.activated.connect(self._on_search_shortcut)

        self.status = self.statusBar()
        self._apply_config()
        if initial_path:
            self.load_file(initial_path)
        else:
            self._update_status()

    def _build_controls(self, mode, bit_width, group_bytes,
                        samples_per_group, bit_order, signed, target_bytes):
        bar = QWidget()
        h = QHBoxLayout(bar)
        h.setContentsMargins(0, 0, 0, 0)

        open_btn = QPushButton("Open…")
        open_btn.clicked.connect(self._on_open)
        h.addWidget(open_btn)

        self.source_edit = QLineEdit()
        self.source_edit.setPlaceholderText("Enter file path or https:// URL then press Enter")
        self.source_edit.returnPressed.connect(self._on_load_source)
        h.addWidget(self.source_edit, 1)

        def sep():
            f = QFrame(); f.setFrameShape(QFrame.VLine); h.addWidget(f)

        # -- Bits group: Bits, Mode (+ grouped-mode extras) --------------
        sep()
        bits_grp = CollapsibleGroup("Bits")
        self.bits_sb = QSpinBox(); self.bits_sb.setRange(0, 64)
        self.bits_sb.setValue(bit_width)
        self.bits_sb.setToolTip("Bits per sample (0 hides the decoded-values panel)")
        self.bits_sb.valueChanged.connect(self._apply_config)
        bits_grp.add_widget(self.bits_sb)

        bits_grp.add_label("Mode:")
        self.mode_cb = QComboBox()
        self.mode_cb.addItems(["native", "continuous", "grouped"])
        self.mode_cb.setCurrentText(mode)
        self.mode_cb.currentTextChanged.connect(self._apply_config)
        bits_grp.add_widget(self.mode_cb)

        self.grp_lbl = bits_grp.add_label("Group bytes:")
        self.grp_sb = QSpinBox(); self.grp_sb.setRange(1, 64)
        self.grp_sb.setValue(group_bytes)
        self.grp_sb.valueChanged.connect(self._apply_config)
        bits_grp.add_widget(self.grp_sb)

        self.spg_lbl = bits_grp.add_label("Samples/grp:")
        self.spg_sb = QSpinBox(); self.spg_sb.setRange(1, 64)
        self.spg_sb.setValue(samples_per_group)
        self.spg_sb.valueChanged.connect(self._apply_config)
        bits_grp.add_widget(self.spg_sb)
        h.addWidget(bits_grp)

        # -- Order group: Order, Signed ------------------------------------
        sep()
        order_grp = CollapsibleGroup("Order")
        self.order_cb = QComboBox()
        self.order_cb.addItems(["msb", "lsb"])
        self.order_cb.setCurrentText(bit_order)
        self.order_cb.currentTextChanged.connect(self._apply_config)
        order_grp.add_widget(self.order_cb)

        self.signed_cb = QCheckBox("Signed")
        self.signed_cb.setChecked(signed)
        self.signed_cb.stateChanged.connect(self._apply_config)
        order_grp.add_widget(self.signed_cb)
        h.addWidget(order_grp)

        # -- View group: View (decode), Bytes/row, ASCII -------------------
        sep()
        view_grp = CollapsibleGroup("View")
        self.disp_cb = QComboBox()
        self.disp_cb.addItems(["decimal", "hex"])
        self.disp_cb.currentTextChanged.connect(self._apply_config)
        view_grp.add_widget(self.disp_cb)

        view_grp.add_label("Bytes/row:")
        self.bpr_cb = QComboBox()
        self.bpr_cb.addItems(["8", "16", "32"])
        self.bpr_cb.setCurrentText(str(target_bytes))
        self.bpr_cb.currentTextChanged.connect(self._apply_config)
        view_grp.add_widget(self.bpr_cb)

        self.ascii_cb = QCheckBox("ASCII")
        self.ascii_cb.setChecked(True)
        self.ascii_cb.stateChanged.connect(self._apply_config)
        view_grp.add_widget(self.ascii_cb)
        h.addWidget(view_grp)

        self.image_btn = QPushButton("Image…")
        self.image_btn.clicked.connect(self._on_image)
        h.addWidget(self.image_btn)

        sep()
        self.search_btn = QPushButton("Search")
        self.search_btn.setCheckable(True)
        self.search_btn.setToolTip("Find hex bytes, ASCII text, or decoded values (Ctrl+F)")
        self.search_btn.clicked.connect(self._on_toggle_search)
        h.addWidget(self.search_btn)

        h.addStretch(1)

        self.theme_btn = QPushButton("◑")   # ◑ half-black/half-white circle
        self.theme_btn.setFixedSize(28, 28)
        self.theme_btn.setToolTip("Toggle light / dark theme")
        self.theme_btn.clicked.connect(self._on_toggle_theme)
        h.addWidget(self.theme_btn)

        self.about_btn = QPushButton("?")
        self.about_btn.setFixedSize(28, 28)
        self.about_btn.setToolTip("Show the About dialog (version and credits)")
        self.about_btn.clicked.connect(self._on_about)
        h.addWidget(self.about_btn)
        return bar

    def register_single_dialog(self, dlg):
        """Track (or clear) the dialog that owns single-viewer mode."""
        self._img_dialog = dlg

    def _current_offset(self):
        return self.view.sel_byte if self.view.sel_byte is not None else 0

    def _on_image(self):
        # Single Viewer: reuse the open window, re-point it at the current
        # selection, and redraw — instead of opening another window.
        if self.img_settings.get("single") and self._img_dialog is not None:
            dlg = self._img_dialog
            dlg.set_offset(self._current_offset())
            dlg.draw()
            dlg.show()
            dlg.raise_()
            dlg.activateWindow()
            return
        dlg = ImageDialog(self.view, self, owner=self)
        if dlg.single_cb.isChecked():
            self.register_single_dialog(dlg)
        dlg.show()

    def _on_about(self):
        getattr(AboutDialog(self), _QT_EXEC)()

    def _on_toggle_search(self):
        self.search_bar.setVisible(self.search_btn.isChecked())

    def _on_search_shortcut(self):
        self.search_btn.setChecked(True)
        self.search_bar.setVisible(True)
        self.search_bar.edit.setFocus()
        self.search_bar.edit.selectAll()

    def _on_search_closed(self):
        self.search_btn.setChecked(False)
        self.search_bar.setVisible(False)
        self._update_status()

    def _on_toggle_theme(self):
        """Flip light/dark. The button's own glyph never changes — only the
        app's colors do — per the request that drove this feature."""
        apply_theme(not IS_DARK)
        self.view.viewport().update()
        if self._img_dialog is not None:
            self._img_dialog.canvas.update()

    def _apply_config(self, *_):
        mode = self.mode_cb.currentText()
        grouped = (mode == "grouped")
        native = (mode == "native")
        self.grp_lbl.setVisible(grouped)
        self.grp_sb.setVisible(grouped)
        self.spg_lbl.setVisible(grouped)
        self.spg_sb.setVisible(grouped)
        self.bits_sb.setEnabled(not native)

        up = BitUnpacker(
            mode=mode,
            bit_width=self.bits_sb.value(),
            group_bytes=self.grp_sb.value(),
            samples_per_group=self.spg_sb.value(),
            bit_order=self.order_cb.currentText(),
            signed=self.signed_cb.isChecked(),
        )
        self.view.set_hex_decode(self.disp_cb.currentText() == "hex")
        self.view.set_show_ascii(self.ascii_cb.isChecked())
        self.view.set_show_decode(self.bits_sb.value() > 0)
        self.view.set_unpacker(up, target_bytes=int(self.bpr_cb.currentText()))
        self.search_bar.set_ascii_available(self.ascii_cb.isChecked())
        self.search_bar.set_dec_available(self.bits_sb.value() > 0)
        self._update_status()

    def _on_open(self):
        path, _ = QFileDialog.getOpenFileName(self, "Open binary file")
        if path:
            self.source_edit.setText(path)
            self.load_file(path)

    def _on_load_source(self):
        src = self.source_edit.text().strip()
        if src:
            self.load_file(src)

    def load_file(self, path):
        try:
            data = load_bytes(path)
        except Exception as e:
            self.status.showMessage("Error: %s" % e)
            return
        self.view.set_data(data)
        self.search_bar.reset()
        self._path = path
        self.source_edit.setText(path)
        self.setWindowTitle("bit-viewer %s — %s" % (VERSION, _display_name(path)))
        self._update_status()

    def _update_status(self, *_):
        v = self.view
        parts = ["%d bytes   %d bytes/row   %d samples/row"
                 % (len(v.data), v.bytes_per_row, v.samples_per_row)]
        sel = v.selection_info()
        if sel:
            parts.append(sel)
        if self.search_bar.isVisible():
            search_info = self.search_bar.status_text()
            if search_info:
                parts.append(search_info)
        self.status.showMessage("    |    ".join(parts))


# ---------------------------------------------------------------------------
# Headless helpers
# ---------------------------------------------------------------------------

def dump_samples(args):
    """Print the first N decoded samples to stdout (no GUI)."""
    data = load_bytes(args.input)
    up = BitUnpacker(mode=args.mode, bit_width=args.bits,
                     group_bytes=args.group_bytes,
                     samples_per_group=args.samples_per_group,
                     bit_order=args.order, signed=args.signed)
    bpr, spr = up.row_layout(args.bytes_per_row)
    print("# mode=%s bits=%d order=%s signed=%s  bytes/row=%d samples/row=%d  total=%d bytes"
          % (args.mode, up.bit_width, args.order, args.signed, bpr, spr, len(data)))
    shown = 0
    row = 0
    while shown < args.dump and row * bpr < len(data):
        samples = up.decode_row(data, row * bpr, bpr)
        for bit_off, val in samples:
            if shown >= args.dump:
                break
            gi = row * bpr + bit_off // 8
            print("  #%-6d @0x%-6X  %6d  0x%X" % (shown, gi, val, val & ((1 << up.bit_width) - 1)))
            shown += 1
        row += 1


def selftest():
    """Verify the unpacker against the spec examples."""
    ok = True

    # Example 1: continuous 9-bit, MSB-first. Pack 0,1,2,3,...
    vals = [0, 1, 2, 3, 0x1FF, 256, 9, 9]
    W = 9
    acc = 0
    for v in vals:
        acc = (acc << W) | (v & 0x1FF)
    nbytes = (len(vals) * W + 7) // 8
    data = acc.to_bytes(nbytes, 'big')
    up = BitUnpacker('continuous', 9, bit_order='msb')
    got = [v for _, v in up.decode_row(data, 0, nbytes)][:len(vals)]
    print("continuous msb: expect %s got %s  %s" % (vals, got, "OK" if got == vals else "FAIL"))
    ok &= (got == vals)

    # Example 2: grouped, two 9-bit in 3 bytes (6 pad bits), MSB-first.
    # group bits: [s0:9][s1:9][pad:6]
    def pack_group(a, b):
        g = (a & 0x1FF) << 15 | (b & 0x1FF) << 6
        return g.to_bytes(3, 'big')
    data = pack_group(257, 42) + pack_group(0x1FF, 1)
    up = BitUnpacker('grouped', 9, group_bytes=3, samples_per_group=2, bit_order='msb')
    got = [v for _, v in up.decode_row(data, 0, 6)]
    exp = [257, 42, 0x1FF, 1]
    print("grouped msb:    expect %s got %s  %s" % (exp, got, "OK" if got == exp else "FAIL"))
    ok &= (got == exp)

    # Example 3: native 8-bit
    data = bytes([0, 127, 128, 255])
    up = BitUnpacker('native')
    got = [v for _, v in up.decode_row(data, 0, 4)]
    print("native:         expect %s got %s  %s" % (list(data), got, "OK" if got == list(data) else "FAIL"))
    ok &= (got == list(data))

    # Signed round-trip (9-bit): 0x1FF -> -1
    up = BitUnpacker('continuous', 9, bit_order='msb', signed=True)
    # two 9-bit samples left-aligned in 3 bytes (6 trailing pad bits)
    data = ((0x1FF << 9 | 0x100) << 6).to_bytes(3, 'big')  # -1, then -256
    got = [v for _, v in up.decode_row(data, 0, 3)][:2]
    print("signed 9-bit:   expect [-1, -256] got %s  %s" % (got, "OK" if got == [-1, -256] else "FAIL"))
    ok &= (got == [-1, -256])

    print("\n%s" % ("ALL PASS" if ok else "SOME FAILED"))
    return 0 if ok else 1


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

_MODES = ["native", "continuous", "grouped"]


def _mode_arg(value):
    """Resolve a (possibly partial) mode name to its full form."""
    v = value.lower()
    if v in _MODES:
        return v
    matches = [m for m in _MODES if m.startswith(v)]
    if len(matches) == 1:
        return matches[0]
    if not matches:
        raise argparse.ArgumentTypeError(
            "invalid mode %r (choose from %s)" % (value, ", ".join(_MODES)))
    raise argparse.ArgumentTypeError(
        "ambiguous mode %r (matches %s)" % (value, ", ".join(matches)))


def main():
    parser = argparse.ArgumentParser(
        description="Hex viewer with configurable bit-packing decode.",
        epilog="bit-viewer %s\nCopyright (c) 2026 LanDen Labs - Dennis Lang" % VERSION,
        formatter_class=type(
            "Fmt",
            (argparse.ArgumentDefaultsHelpFormatter,
             argparse.RawDescriptionHelpFormatter),
            {}))
    parser.add_argument("--version", "-V", action="version",
                        version="bit-viewer %s" % VERSION)
    parser.add_argument("input_arg", nargs="?", metavar="input",
                        help="binary file or https:// URL to open (positional; overridden by --input)")
    parser.add_argument("--input", "--in", "-i", dest="input", default=None,
                        help="binary file or https:// URL to open")
    parser.add_argument("--mode", type=_mode_arg, default="continuous",
                        help="native | continuous | grouped (prefix ok)")
    parser.add_argument("--bits", type=int, default=9, help="bit width per sample")
    parser.add_argument("--group-bytes", type=int, default=3,
                        help="bytes per group (grouped mode)")
    parser.add_argument("--samples-per-group", type=int, default=2,
                        help="samples per group (grouped mode)")
    parser.add_argument("--order", choices=["msb", "lsb"], default="msb",
                        help="bit order: msb-first or lsb-first")
    parser.add_argument("--signed", action="store_true")
    parser.add_argument("--bytes-per-row", type=int, default=16,
                        help="target bytes/row (snapped to whole samples)")
    parser.add_argument("--dump", type=int, metavar="N",
                        help="headless: print first N decoded samples and exit")
    parser.add_argument("--selftest", action="store_true",
                        help="run unpacker self-tests and exit")
    args = parser.parse_args()
    if not args.input:
        args.input = args.input_arg

    if args.selftest:
        sys.exit(selftest())
    if args.dump is not None:
        if not args.input:
            parser.error("--dump requires an input file")
        dump_samples(args)
        return

    app = QApplication(sys.argv)
    app.setApplicationName("bit-viewer")
    app.setWindowIcon(app_icon())
    apply_theme(False)
    win = MainWindow(
        initial_path=args.input,
        mode=args.mode,
        bit_width=args.bits,
        group_bytes=args.group_bytes,
        samples_per_group=args.samples_per_group,
        bit_order=args.order,
        signed=args.signed,
        target_bytes=args.bytes_per_row,
    )
    win.show()
    sys.exit(getattr(app, _QT_EXEC)())


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        pass
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        sys.exit(130)
    except Exception:
        print("\n" + "=" * 40, file=sys.stderr)
        print("CRITICAL ERROR: Unexpected exception caught", file=sys.stderr)
        print("=" * 40, file=sys.stderr)
        traceback.print_exc(file=sys.stderr)
        sys.exit(1)
