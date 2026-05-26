#!/usr/bin/env python3
"""
Batch Image Resizer - 批量图片缩放工具
Supports JPG, PNG, GIF (static), BMP, WebP, TIFF.
Preserves transparency for PNG/GIF.
"""

import os
import sys
import threading
import tkinter as tk
from tkinter import ttk, filedialog, messagebox

import numpy as np
from scipy import ndimage
from PIL import Image, ImageTk, UnidentifiedImageError

# ── DPI Awareness (Windows) ──────────────────────────────────────────────
if sys.platform == "win32":
    try:
        from ctypes import windll

        windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

# ── Optional: drag-drop support ──────────────────────────────────────────
try:
    from tkinterdnd2 import TkinterDnD, DND_FILES

    HAS_DND = True
except ImportError:
    HAS_DND = False

# ── Constants ────────────────────────────────────────────────────────────
SUPPORTED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".gif",
    ".bmp",
    ".webp",
    ".tiff",
    ".tif",
}

# Use Segoe UI on Windows (crisp rendering), fall back gracefully
if sys.platform == "win32":
    UI_FONT = ("Segoe UI", 10)
    UI_FONT_BOLD = ("Segoe UI", 10, "bold")
    UI_FONT_SM = ("Segoe UI", 9)
    LIST_FONT = ("Consolas", 11)
    TITLE_FONT = ("Segoe UI", 14, "bold")
    PCT_FONT = ("Segoe UI", 13, "bold")
    SIZE_FONT = ("Segoe UI", 10)
else:
    UI_FONT = ("", 10)
    UI_FONT_BOLD = ("", 10, "bold")
    UI_FONT_SM = ("", 9)
    LIST_FONT = ("monospace", 11)
    TITLE_FONT = ("", 14, "bold")
    PCT_FONT = ("", 13, "bold")
    SIZE_FONT = ("", 10)


# ═══════════════════════════════════════════════════════════════════════════
#  MAIN APPLICATION
# ═══════════════════════════════════════════════════════════════════════════


class BatchImageResizer:
    """Batch image resizing tool with GUI."""

    def __init__(self):
        # ── Root window ──
        if HAS_DND:
            self.root = TkinterDnD.Tk()
        else:
            self.root = tk.Tk()

        self.root.title("Batch Image Resizer  |  批量图片缩放工具")
        self.root.geometry("1250x750")
        self.root.minsize(950, 550)

        # ── Application state ──
        self.image_files = []  # list of file paths
        self.selected_index = -1  # currently selected in file list
        self._pixel_updating = False  # guard against recursive trace
        self._cached_thumb = None  # cached PhotoImage for preview

        # ── Tk variables ──
        self.resize_mode = tk.StringVar(value="percentage")
        self.percentage = tk.DoubleVar(value=80)
        self.pixel_width = tk.StringVar(value="")
        self.pixel_height = tk.StringVar(value="")
        self.aspect_locked = tk.BooleanVar(value=True)
        self.output_mode = tk.StringVar(value="new_dir")
        self.output_dir = tk.StringVar(value="")
        self.remove_edge_white = tk.BooleanVar(value=False)
        self.white_threshold = tk.IntVar(value=250)

        # ── Build interface ──
        self._configure_styles()
        self._build_ui()
        self._setup_traces()

    def _configure_styles(self):
        """Set default fonts for all ttk widgets."""
        style = ttk.Style()
        style.configure(".", font=UI_FONT)
        style.configure("TLabel", font=UI_FONT)
        style.configure("TButton", font=UI_FONT)
        style.configure("TRadiobutton", font=UI_FONT)
        style.configure("TCheckbutton", font=UI_FONT)
        style.configure("TLabelframe.Label", font=UI_FONT_BOLD)
        style.configure("TEntry", font=UI_FONT)

    # ──────────────────────────────────────────────────────────────────────
    #  UI CONSTRUCTION
    # ──────────────────────────────────────────────────────────────────────

    def _build_ui(self):
        """Construct all UI panels."""
        self.root.configure(bg="#f0f0f0")

        main = ttk.Frame(self.root, padding=(12, 10, 12, 10))
        main.pack(fill=tk.BOTH, expand=True)

        # Title bar
        title_frame = ttk.Frame(main)
        title_frame.pack(fill=tk.X, pady=(0, 8))
        ttk.Label(
            title_frame,
            text="Batch Image Resizer  批量图片缩放工具",
            font=TITLE_FONT,
        ).pack(side=tk.LEFT)
        if not HAS_DND:
            note = ttk.Label(
                title_frame,
                text="(drag-drop disabled — pip install tkinterdnd2 to enable)",
                foreground="#999",
                font=UI_FONT_SM,
            )
            note.pack(side=tk.RIGHT)

        # Separator
        ttk.Separator(main, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=(0, 8))

        # ── Three-column content area ──
        content = ttk.Frame(main)
        content.pack(fill=tk.BOTH, expand=True)
        content.columnconfigure(0, minsize=260)
        content.columnconfigure(1, weight=1)
        content.columnconfigure(2, minsize=300)
        content.rowconfigure(0, weight=1)

        self._build_file_panel(content)
        self._build_preview_panel(content)
        self._build_settings_panel(content)

        # ── Bottom bar ──
        bottom = ttk.Frame(main)
        bottom.pack(fill=tk.X, pady=(10, 0))

        self.process_btn = ttk.Button(
            bottom,
            text="Start Processing  |  开始处理",
            command=self._start_processing,
            width=28,
        )
        self.process_btn.pack(side=tk.LEFT, padx=(0, 12))

        self.progress_var = tk.DoubleVar(value=0)
        self.progress_bar = ttk.Progressbar(
            bottom, variable=self.progress_var, length=300, mode="determinate"
        )
        self.progress_bar.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 12))

        self.status_label = ttk.Label(bottom, text="Ready  |  就绪", foreground="#888")
        self.status_label.pack(side=tk.RIGHT)

    # ── LEFT PANEL: File List ──────────────────────────────────────────

    def _build_file_panel(self, parent):
        frame = ttk.LabelFrame(parent, text=" Image List  |  图片列表 ", padding=8)
        frame.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        frame.rowconfigure(1, weight=1)
        frame.columnconfigure(0, weight=1)

        # Count label
        self.file_count_label = ttk.Label(
            frame, text="No images loaded  |  未添加图片", foreground="#999"
        )
        self.file_count_label.grid(row=0, column=0, sticky="w", pady=(0, 4))

        # Listbox with scrollbar
        list_container = ttk.Frame(frame)
        list_container.grid(row=1, column=0, sticky="nsew")
        list_container.rowconfigure(0, weight=1)
        list_container.columnconfigure(0, weight=1)

        self.file_listbox = tk.Listbox(
            list_container,
            selectmode=tk.EXTENDED,
            font=LIST_FONT,
            activestyle="none",
            exportselection=False,
            relief=tk.FLAT,
            borderwidth=1,
            highlightthickness=1,
            highlightcolor="#bbb",
            selectbackground="#0078d4",
            selectforeground="#fff",
        )
        self.file_listbox.grid(row=0, column=0, sticky="nsew")

        scrollbar = ttk.Scrollbar(
            list_container, orient=tk.VERTICAL, command=self.file_listbox.yview
        )
        scrollbar.grid(row=0, column=1, sticky="ns")
        self.file_listbox.configure(yscrollcommand=scrollbar.set)
        self.file_listbox.bind("<<ListboxSelect>>", self._on_list_select)

        # Drag-drop registration
        if HAS_DND:
            self.file_listbox.drop_target_register(DND_FILES)
            self.file_listbox.dnd_bind("<<Drop>>", self._on_drop_files)

        # Buttons
        btn_row = ttk.Frame(frame)
        btn_row.grid(row=2, column=0, sticky="ew", pady=(6, 0))
        ttk.Button(
            btn_row,
            text="+ Add Files  |  添加文件",
            command=self._browse_files,
            width=20,
        ).pack(side=tk.LEFT, padx=(0, 4))
        ttk.Button(
            btn_row,
            text="Remove Selected  |  移除选中",
            command=self._remove_selected,
            width=20,
        ).pack(side=tk.LEFT)

    # ── CENTER PANEL: Preview ──────────────────────────────────────────

    def _build_preview_panel(self, parent):
        frame = ttk.LabelFrame(parent, text=" Preview  |  预览 ", padding=8)
        frame.grid(row=0, column=1, sticky="nsew", padx=(0, 8))
        frame.rowconfigure(0, weight=1)
        frame.columnconfigure(0, weight=1)

        self.preview_canvas = tk.Canvas(
            frame, bg="#e8e8e8", highlightthickness=0
        )
        self.preview_canvas.grid(row=0, column=0, sticky="nsew")
        self.preview_canvas.bind("<Configure>", lambda e: self._refresh_preview())

        info_row = ttk.Frame(frame)
        info_row.grid(row=1, column=0, sticky="ew", pady=(6, 0))
        info_row.columnconfigure(1, weight=1)

        ttk.Label(info_row, text="Original:", font=SIZE_FONT).grid(
            row=0, column=0, padx=(0, 6))
        self.orig_size_label = ttk.Label(
            info_row, text="", foreground="#666", font=SIZE_FONT
        )
        self.orig_size_label.grid(row=0, column=1, sticky="w")

        ttk.Label(info_row, text="Resized:", font=SIZE_FONT).grid(
            row=0, column=2, padx=(20, 6))
        self.resized_size_label = ttk.Label(
            info_row, text="", foreground="#666", font=SIZE_FONT
        )
        self.resized_size_label.grid(row=0, column=3, sticky="w")

        # Placeholder
        self._show_preview_placeholder()

    # ── RIGHT PANEL: Settings ──────────────────────────────────────────

    def _build_settings_panel(self, parent):
        frame = ttk.LabelFrame(parent, text=" Settings  |  设置 ", padding=10)
        frame.grid(row=0, column=2, sticky="nsew")
        frame.columnconfigure(0, weight=1)

        # ── Resize mode ──
        mode_frame = ttk.LabelFrame(frame, text=" Resize Mode  |  缩放模式 ", padding=8)
        mode_frame.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        mode_frame.columnconfigure(0, weight=1)

        rb1 = ttk.Radiobutton(
            mode_frame,
            text="Percentage  |  百分比",
            variable=self.resize_mode,
            value="percentage",
            command=self._on_mode_change,
        )
        rb1.grid(row=0, column=0, sticky="w")
        rb2 = ttk.Radiobutton(
            mode_frame,
            text="Pixel Values  |  像素值",
            variable=self.resize_mode,
            value="pixels",
            command=self._on_mode_change,
        )
        rb2.grid(row=1, column=0, sticky="w", pady=(4, 0))

        # ── Percentage panel ──
        self.pct_frame = ttk.Frame(frame, padding=(4, 0))
        self.pct_frame.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        self.pct_frame.columnconfigure(0, weight=1)

        pct_row = ttk.Frame(self.pct_frame)
        pct_row.grid(row=0, column=0, sticky="ew")
        pct_row.columnconfigure(1, weight=1)

        ttk.Label(pct_row, text="Scale  |  缩放:").grid(row=0, column=0, padx=(0, 6))
        self.pct_value_label = ttk.Label(
            pct_row, text="80%", width=6, anchor=tk.CENTER, font=PCT_FONT
        )
        self.pct_value_label.grid(row=0, column=2, padx=(6, 0))

        self.pct_slider = ttk.Scale(
            self.pct_frame,
            from_=10,
            to=200,
            variable=self.percentage,
            command=self._on_slider_change,
            orient=tk.HORIZONTAL,
        )
        self.pct_slider.grid(row=1, column=0, sticky="ew", pady=(4, 6))

        # Quick buttons
        quick_frame = ttk.Frame(self.pct_frame)
        quick_frame.grid(row=2, column=0, sticky="ew")
        for val in [25, 50, 75, 100, 150]:
            btn = ttk.Button(
                quick_frame,
                text=f"{val}%",
                width=5,
                command=lambda v=val: self._set_quick_pct(v),
            )
            btn.pack(side=tk.LEFT, padx=1)

        # ── Pixel panel ──
        self.px_frame = ttk.Frame(frame, padding=(4, 0))
        self.px_frame.grid(row=2, column=0, sticky="ew", pady=(0, 10))
        self.px_frame.columnconfigure(0, weight=1)

        w_row = ttk.Frame(self.px_frame)
        w_row.grid(row=0, column=0, sticky="ew", pady=(0, 6))
        ttk.Label(w_row, text="Width  |  宽度:").pack(side=tk.LEFT, padx=(0, 6))
        self.width_entry = ttk.Entry(w_row, textvariable=self.pixel_width, width=10)
        self.width_entry.pack(side=tk.LEFT)
        ttk.Label(w_row, text="px").pack(side=tk.LEFT, padx=(4, 0))

        h_row = ttk.Frame(self.px_frame)
        h_row.grid(row=1, column=0, sticky="ew")
        ttk.Label(h_row, text="Height  |  高度:").pack(side=tk.LEFT, padx=(0, 6))
        self.height_entry = ttk.Entry(h_row, textvariable=self.pixel_height, width=10)
        self.height_entry.pack(side=tk.LEFT)
        ttk.Label(h_row, text="px").pack(side=tk.LEFT, padx=(4, 0))

        self.lock_check = ttk.Checkbutton(
            self.px_frame,
            text="Lock Aspect Ratio  |  锁定宽高比",
            variable=self.aspect_locked,
        )
        self.lock_check.grid(row=2, column=0, sticky="w", pady=(8, 0))

        # ── Output options ──
        out_frame = ttk.LabelFrame(frame, text=" Output  |  输出 ", padding=8)
        out_frame.grid(row=3, column=0, sticky="ew")
        out_frame.columnconfigure(0, weight=1)

        ttk.Radiobutton(
            out_frame,
            text="Overwrite original  |  覆盖原图",
            variable=self.output_mode,
            value="overwrite",
        ).grid(row=0, column=0, sticky="w")
        ttk.Radiobutton(
            out_frame,
            text="Save to new folder  |  另存到目录",
            variable=self.output_mode,
            value="new_dir",
        ).grid(row=1, column=0, sticky="w", pady=(4, 0))

        dir_row = ttk.Frame(out_frame)
        dir_row.grid(row=2, column=0, sticky="ew", pady=(8, 0))
        dir_row.columnconfigure(0, weight=1)

        self.dir_entry = ttk.Entry(
            dir_row, textvariable=self.output_dir, state="readonly"
        )
        self.dir_entry.grid(row=0, column=0, sticky="ew", padx=(0, 4))
        ttk.Button(
            dir_row, text="Browse  |  浏览", command=self._browse_output_dir, width=14
        ).grid(row=0, column=1)

        sep2 = ttk.Separator(out_frame, orient=tk.HORIZONTAL)
        sep2.grid(row=3, column=0, sticky="ew", pady=(10, 8))

        self.edge_check = ttk.Checkbutton(
            out_frame,
            text="Edge white → transparent  |  边缘白色转透明",
            variable=self.remove_edge_white,
            command=self._on_edge_white_toggle,
        )
        self.edge_check.grid(row=4, column=0, sticky="w")

        self.threshold_frame = ttk.Frame(out_frame)
        self.threshold_frame.grid(row=5, column=0, sticky="ew", pady=(4, 0))
        self.threshold_frame.columnconfigure(1, weight=1)

        ttk.Label(self.threshold_frame, text="Threshold  |  阈值:").grid(
            row=0, column=0, padx=(0, 6))
        self.threshold_val_label = ttk.Label(
            self.threshold_frame, text="250", width=4, anchor=tk.E,
            font=UI_FONT_BOLD
        )
        self.threshold_val_label.grid(row=0, column=2, padx=(6, 0))

        self.threshold_slider = ttk.Scale(
            self.threshold_frame, from_=200, to=255, variable=self.white_threshold,
            command=self._on_threshold_change, orient=tk.HORIZONTAL
        )
        self.threshold_slider.grid(row=1, column=0, columnspan=3,
                                   sticky="ew", pady=(2, 0))

        # Initially disabled until checkbox is ticked
        self._on_edge_white_toggle()

        # Initially show percentage mode
        self._on_mode_change()

    # ──────────────────────────────────────────────────────────────────────
    #  TRACE SETUP
    # ──────────────────────────────────────────────────────────────────────

    def _setup_traces(self):
        """Set up variable traces for pixel input."""
        self.pixel_width.trace_add("write", lambda *_: self._on_pixel_input("width"))
        self.pixel_height.trace_add("write", lambda *_: self._on_pixel_input("height"))

    # ──────────────────────────────────────────────────────────────────────
    #  MODE SWITCHING
    # ──────────────────────────────────────────────────────────────────────

    def _on_mode_change(self):
        """Toggle between percentage and pixel modes."""
        mode = self.resize_mode.get()
        if mode == "percentage":
            for child in self.px_frame.winfo_children():
                self._set_frame_state(self.px_frame, "disabled")
            for child in self.pct_frame.winfo_children():
                self._set_frame_state(self.pct_frame, "normal")
        else:
            for child in self.pct_frame.winfo_children():
                self._set_frame_state(self.pct_frame, "disabled")
            for child in self.px_frame.winfo_children():
                self._set_frame_state(self.px_frame, "normal")
            # Pre-fill with original image dimensions
            self._prefill_pixel_values()
        self._refresh_preview()

    def _prefill_pixel_values(self):
        """Fill width/height entries with the selected image's original size."""
        if self.selected_index < 0:
            return
        img = self._get_original_image(self.selected_index)
        if img is None:
            return
        self._pixel_updating = True
        self.pixel_width.set(str(img.size[0]))
        self.pixel_height.set(str(img.size[1]))
        self._pixel_updating = False

    def _set_frame_state(self, frame, state):
        """Recursively set state for all children of a frame."""
        for child in frame.winfo_children():
            try:
                child.configure(state=state)
            except tk.TclError:
                pass
            if isinstance(child, ttk.Frame):
                self._set_frame_state(child, state)

    # ── Edge white toggle / threshold ─────────────────────────────────────

    def _on_edge_white_toggle(self):
        """Enable/disable threshold slider based on checkbox."""
        enabled = self.remove_edge_white.get()
        state = "normal" if enabled else "disabled"
        for child in self.threshold_frame.winfo_children():
            try:
                child.configure(state=state)
            except tk.TclError:
                pass
        self._refresh_preview()

    # ── Debounced preview for sliders ──────────────────────────────────────

    def _debounce_preview(self):
        """Schedule a preview refresh; cancels any pending refresh first."""
        if hasattr(self, "_debounce_id") and self._debounce_id:
            self.root.after_cancel(self._debounce_id)
        self._debounce_id = self.root.after(150, self._refresh_preview)

    def _on_threshold_change(self, val):
        """Update threshold label and debounce preview when slider moves."""
        val_int = int(float(val))
        self.threshold_val_label.configure(text=str(val_int))
        self._debounce_preview()

    # ──────────────────────────────────────────────────────────────────────
    #  SLIDER / PIXEL HANDLERS
    # ──────────────────────────────────────────────────────────────────────

    def _on_slider_change(self, val):
        """Update percentage label and debounce preview when slider moves."""
        pct = int(float(val))
        self.pct_value_label.configure(text=f"{pct}%")
        self._debounce_preview()

    def _set_quick_pct(self, val):
        """Set slider to a quick-preset value."""
        self.percentage.set(val)
        self.pct_value_label.configure(text=f"{val}%")
        self._refresh_preview()

    def _on_pixel_input(self, source):
        """Handle pixel input with aspect ratio auto-calculation."""
        if self._pixel_updating:
            return
        if not self.aspect_locked.get():
            self._refresh_preview()
            return
        if self.selected_index < 0:
            return

        img = self._get_original_image(self.selected_index)
        if img is None:
            return

        orig_w, orig_h = img.size
        ratio = orig_h / orig_w

        self._pixel_updating = True
        try:
            if source == "width":
                w_text = self.pixel_width.get().strip()
                if w_text and w_text.isdigit():
                    w = int(w_text)
                    h = int(round(w * ratio))
                    self.pixel_height.set(str(h))
            elif source == "height":
                h_text = self.pixel_height.get().strip()
                if h_text and h_text.isdigit():
                    h = int(h_text)
                    w = int(round(h / ratio))
                    self.pixel_width.set(str(w))
        finally:
            self._pixel_updating = False
        self._refresh_preview()

    # ──────────────────────────────────────────────────────────────────────
    #  IMAGE I/O HELPERS
    # ──────────────────────────────────────────────────────────────────────

    def _get_original_image(self, index):
        """Load and return a PIL Image for the given file index (cached)."""
        if index < 0 or index >= len(self.image_files):
            return None
        path = self.image_files[index]
        if path in getattr(self, "_img_cache", {}):
            return self._img_cache[path]
        try:
            img = Image.open(path)
            # For GIF, take first frame
            if getattr(img, "is_animated", False):
                img.seek(0)
            img.load()
            if not hasattr(self, "_img_cache"):
                self._img_cache = {}
            self._img_cache[path] = img
            return img
        except (UnidentifiedImageError, OSError, Exception):
            return None

    def _compute_new_size(self, orig_w, orig_h):
        """Compute target dimensions based on current settings."""
        mode = self.resize_mode.get()
        if mode == "percentage":
            pct = self.percentage.get() / 100.0
            return int(round(orig_w * pct)), int(round(orig_h * pct))
        else:
            w_text = self.pixel_width.get().strip()
            h_text = self.pixel_height.get().strip()
            if w_text and w_text.isdigit() and h_text and h_text.isdigit():
                return int(w_text), int(h_text)
            # If not both filled, compute from whichever is set
            ratio = orig_h / orig_w
            if w_text and w_text.isdigit():
                return int(w_text), int(round(int(w_text) * ratio))
            if h_text and h_text.isdigit():
                return int(round(int(h_text) / ratio)), int(h_text)
            return orig_w, orig_h

    def _resize_image(self, img, new_size):
        """Resize a PIL image with LANCZOS filter, preserving mode."""
        return img.resize(new_size, Image.LANCZOS)

    def _remove_edge_white(self, img):
        """Flood-fill from edges using SciPy morphological propagation."""

        # Convert to RGBA
        if img.mode == "RGBA":
            pass
        elif img.mode == "LA":
            r, g, b, a = img.split()
            img = Image.merge("RGBA", (r, r, r, a))
        else:
            img = img.convert("RGBA")

        arr = np.array(img, dtype=np.uint8)
        t = self.white_threshold.get()

        # White-pixel mask: near-white AND not already transparent
        white = (
            (arr[:, :, 0] >= t)
            & (arr[:, :, 1] >= t)
            & (arr[:, :, 2] >= t)
            & (arr[:, :, 3] > 0)
        )

        # Edge seeds: white pixels touching image borders
        filled = np.zeros(arr.shape[:2], dtype=bool)
        filled[0, :] = white[0, :]
        filled[-1, :] = white[-1, :]
        filled[:, 0] = white[:, 0]
        filled[:, -1] = white[:, -1]

        if not filled.any():
            return img  # nothing white on edges, skip

        # Single C-level call — propagates seeds through the white mask
        filled = ndimage.binary_propagation(filled, mask=white)

        arr[filled, 3] = 0
        return Image.fromarray(arr, mode="RGBA")

    # ──────────────────────────────────────────────────────────────────────
    #  PREVIEW
    # ──────────────────────────────────────────────────────────────────────

    def _show_preview_placeholder(self):
        """Show placeholder text when no image is selected."""
        self.preview_canvas.delete("all")
        cw = self.preview_canvas.winfo_width() or 200
        ch = self.preview_canvas.winfo_height() or 150
        self.preview_canvas.create_text(
            cw // 2,
            ch // 2,
            text="Select an image to preview\n点击列表中的图片预览",
            fill="#999",
            font=SIZE_FONT,
            justify=tk.CENTER,
            anchor=tk.CENTER,
        )
        self.orig_size_label.configure(text="")
        self.resized_size_label.configure(text="")

    def _refresh_preview(self):
        """Redraw the preview with resized + edge-white-removed image."""
        if self.selected_index < 0 or self.selected_index >= len(self.image_files):
            self._show_preview_placeholder()
            return

        img = self._get_original_image(self.selected_index)
        if img is None:
            self._show_preview_placeholder()
            return

        orig_w, orig_h = img.size
        new_w, new_h = self._compute_new_size(orig_w, orig_h)

        # Update size labels
        self.orig_size_label.configure(
            text=f"{orig_w} x {orig_h} px  ({self._format_size(img)})"
        )
        self.resized_size_label.configure(text=f"{new_w} x {new_h} px")

        # Apply edge-white removal for preview
        preview_img = img.copy()
        if self.remove_edge_white.get():
            try:
                preview_img = self._remove_edge_white(preview_img)
            except Exception:
                pass

        # Draw resized preview
        if (new_w, new_h) != (orig_w, orig_h):
            try:
                resized = self._resize_image(preview_img, (new_w, new_h))
                self._draw_preview_img(resized)
            except Exception:
                self._show_preview_placeholder()
        else:
            self._draw_preview_img(preview_img)

    def _draw_preview_img(self, img):
        """Draw a PIL image scaled to fit the preview canvas."""
        self.preview_canvas.delete("all")
        cw = self.preview_canvas.winfo_width() or 200
        ch = self.preview_canvas.winfo_height() or 150
        if cw < 10 or ch < 10:
            return

        try:
            display_img = img.copy()
            display_img.thumbnail((cw, ch), Image.LANCZOS)
            self._cached_thumb = ImageTk.PhotoImage(display_img)
            cx, cy = cw // 2, ch // 2
            self.preview_canvas.create_image(
                cx, cy, image=self._cached_thumb, anchor=tk.CENTER
            )
        except Exception:
            self.preview_canvas.create_text(
                cw // 2, ch // 2, text="Preview unavailable", fill="#999"
            )

    def _format_size(self, img):
        """Human-readable file size from image object."""
        path = (
            self.image_files[self.selected_index] if self.selected_index >= 0 else None
        )
        if path:
            try:
                size_bytes = os.path.getsize(path)
                if size_bytes < 1024:
                    return f"{size_bytes} B"
                elif size_bytes < 1024 * 1024:
                    return f"{size_bytes / 1024:.1f} KB"
                else:
                    return f"{size_bytes / (1024 * 1024):.2f} MB"
            except OSError:
                pass
        # Estimate from image dimensions and mode
        w, h = img.size
        bpp = 3 if img.mode in ("RGB",) else 4
        est = w * h * bpp
        if est < 1024:
            return f"~{est} B"
        elif est < 1024 * 1024:
            return f"~{est / 1024:.1f} KB"
        else:
            return f"~{est / (1024 * 1024):.2f} MB"

    # ──────────────────────────────────────────────────────────────────────
    #  FILE LIST MANAGEMENT
    # ──────────────────────────────────────────────────────────────────────

    def _add_files(self, paths):
        """Add file paths to the list, filtering duplicates and unsupported formats."""
        added = 0
        for p in paths:
            p = str(p)
            ext = os.path.splitext(p)[1].lower()
            if ext not in SUPPORTED_EXTENSIONS:
                continue
            if p in self.image_files:
                continue
            self.image_files.append(p)
            added += 1

        if added > 0:
            self._refresh_file_list()
            if self.selected_index < 0 and len(self.image_files) > 0:
                self.file_listbox.selection_set(0)
                self._on_list_select()

    def _refresh_file_list(self):
        """Rebuild the listbox contents."""
        self.file_listbox.delete(0, tk.END)
        for p in self.image_files:
            fname = os.path.basename(p)
            try:
                with Image.open(p) as im:
                    w, h = im.size
                display = f"  {fname}    [{w}x{h}]"
            except Exception:
                display = f"  {fname}    [?]"
            self.file_listbox.insert(tk.END, display)

        count = len(self.image_files)
        self.file_count_label.configure(
            text=f"{count} image(s) loaded  |  已加载 {count} 张图片",
            foreground="#333" if count > 0 else "#999",
        )

    def _on_list_select(self, event=None):
        """Handle listbox selection change."""
        sel = self.file_listbox.curselection()
        if sel:
            self.selected_index = sel[0]
        else:
            self.selected_index = -1
        # Pre-fill pixel values if in pixel mode, otherwise clear
        if self.resize_mode.get() == "pixels":
            self._prefill_pixel_values()
        else:
            self._pixel_updating = True
            self.pixel_width.set("")
            self.pixel_height.set("")
            self._pixel_updating = False
        self._refresh_preview()

    def _on_drop_files(self, event):
        """Handle drag-and-drop file events."""
        paths = self._parse_dropped_paths(event.data)
        if paths:
            self._add_files(paths)

    def _parse_dropped_paths(self, data):
        """Parse the tkinterdnd2 drop data string into a list of paths."""
        paths = []
        current = ""
        in_brace = False
        for ch in data:
            if ch == "{":
                in_brace = True
                current = ""
            elif ch == "}":
                in_brace = False
                if current:
                    paths.append(current)
                current = ""
            elif ch == " " and not in_brace:
                if current:
                    paths.append(current)
                current = ""
            else:
                current += ch
        if current:
            paths.append(current)
        return paths

    def _browse_files(self):
        """Open file dialog to select images."""
        ext_str = " ".join(f"*{e}" for e in SUPPORTED_EXTENSIONS)
        filetypes = [
            ("All Images", ext_str),
            ("JPEG", "*.jpg *.jpeg"),
            ("PNG", "*.png"),
            ("GIF", "*.gif"),
            ("BMP", "*.bmp"),
            ("WebP", "*.webp"),
            ("All Files", "*.*"),
        ]
        paths = filedialog.askopenfilenames(
            title="Select Images  |  选择图片", filetypes=filetypes
        )
        if paths:
            self._add_files(paths)

    def _remove_selected(self):
        """Remove selected items from the file list."""
        sel = self.file_listbox.curselection()
        if not sel:
            return
        # Remove in reverse index order
        for idx in sorted(sel, reverse=True):
            if idx < len(self.image_files):
                # Clear cache for removed file
                path = self.image_files.pop(idx)
                if hasattr(self, "_img_cache") and path in self._img_cache:
                    del self._img_cache[path]
        self.selected_index = -1
        self._refresh_file_list()
        self._show_preview_placeholder()

    # ──────────────────────────────────────────────────────────────────────
    #  OUTPUT DIRECTORY
    # ──────────────────────────────────────────────────────────────────────

    def _browse_output_dir(self):
        """Open folder picker for output directory."""
        d = filedialog.askdirectory(title="Select Output Folder  |  选择输出目录")
        if d:
            self.output_dir.set(d)

    # ──────────────────────────────────────────────────────────────────────
    #  BATCH PROCESSING
    # ──────────────────────────────────────────────────────────────────────

    def _start_processing(self):
        """Validate inputs and start batch processing."""
        if not self.image_files:
            messagebox.showwarning(
                "No Images  |  无图片",
                "Please add at least one image first.\n请先添加至少一张图片。",
            )
            return

        output_mode = self.output_mode.get()
        if output_mode == "new_dir":
            out_dir = self.output_dir.get().strip()
            if not out_dir:
                messagebox.showwarning(
                    "No Output Folder  |  未选择输出目录",
                    "Please select an output folder.\n请选择输出目录。",
                )
                return
            if not os.path.isdir(out_dir):
                messagebox.showwarning(
                    "Invalid Folder  |  目录无效",
                    f"The folder does not exist:\n{out_dir}\n\n目录不存在。",
                )
                return

        if output_mode == "overwrite":
            result = messagebox.askyesno(
                "Confirm Overwrite  |  确认覆盖",
                f"This will overwrite {len(self.image_files)} original image(s).\n"
                f"This action cannot be undone.\n\n"
                f"将覆盖 {len(self.image_files)} 张原图，此操作不可撤销。\n\n"
                f"Continue?  |  是否继续？",
                icon="warning",
            )
            if not result:
                return

        # Disable UI during processing
        self._set_ui_enabled(False)
        self.status_label.configure(
            text="Processing...  |  处理中...", foreground="#0078d4"
        )
        self.progress_var.set(0)

        # Run in background thread
        thread = threading.Thread(target=self._process_images, daemon=True)
        thread.start()

    def _set_ui_enabled(self, enabled):
        """Enable or disable interactive UI elements."""
        state = "normal" if enabled else "disabled"
        self.process_btn.configure(state=state)
        for widget in [self.width_entry, self.height_entry]:
            try:
                widget.configure(state=state)
            except Exception:
                pass

    def _process_images(self):
        """Run image processing in a background thread."""
        total = len(self.image_files)
        success = 0
        failed = []
        errors = []

        for i, path in enumerate(self.image_files):
            try:
                img = Image.open(path)
                # Handle animated GIF - take first frame
                if getattr(img, "is_animated", False):
                    img.seek(0)
                img.load()

                orig_w, orig_h = img.size
                new_w, new_h = self._compute_new_size(orig_w, orig_h)
                do_edge_white = self.remove_edge_white.get()

                # Skip if nothing to do
                if (new_w, new_h) == (orig_w, orig_h) and not do_edge_white:
                    success += 1
                    self._update_progress(i + 1, total)
                    continue

                # Keep original for format metadata
                original_img = img

                # Apply edge-white removal (before resize for best quality)
                if do_edge_white:
                    img = self._remove_edge_white(img)

                # Resize
                if (new_w, new_h) != (orig_w, orig_h):
                    resized = self._resize_image(img, (new_w, new_h))
                else:
                    resized = img

                # Determine output path
                output_mode = self.output_mode.get()
                if output_mode == "overwrite":
                    out_path = path
                    # Write to temp first, then replace (safe overwrite)
                    tmp_path = path + ".tmp_resize"
                    self._save_image(resized, original_img, tmp_path)
                    os.replace(tmp_path, out_path)
                else:
                    out_dir = self.output_dir.get().strip()
                    fname = os.path.basename(path)
                    out_path = os.path.join(out_dir, fname)
                    # If file exists, add suffix
                    if os.path.exists(out_path):
                        base, ext = os.path.splitext(fname)
                        counter = 1
                        while os.path.exists(
                            os.path.join(out_dir, f"{base}_{counter}{ext}")
                        ):
                            counter += 1
                        out_path = os.path.join(out_dir, f"{base}_{counter}{ext}")
                    self._save_image(resized, original_img, out_path)

                success += 1

            except Exception as e:
                failed.append(os.path.basename(path))
                errors.append(str(e))

            self._update_progress(i + 1, total)

        # Done — report back on main thread
        self.root.after(0, self._on_processing_done, success, failed, errors, total)

    def _save_image(self, resized_img, original_img, out_path):
        """Save a resized image, preserving format and transparency."""
        ext = os.path.splitext(out_path)[1].lower()
        save_kwargs = {}

        # Determine save parameters based on format
        if ext in (".jpg", ".jpeg"):
            # Convert to RGB if needed (JPEG doesn't support alpha)
            if resized_img.mode in ("RGBA", "LA", "P"):
                resized_img = resized_img.convert("RGB")
            save_kwargs["quality"] = 92
            save_kwargs["optimize"] = True

        elif ext == ".png":
            # Preserve alpha channel
            if resized_img.mode in ("RGBA", "LA"):
                pass  # keep as-is
            elif resized_img.mode == "P" and "transparency" in original_img.info:
                resized_img = resized_img.convert("RGBA")
            elif resized_img.mode == "RGB":
                pass  # no alpha needed
            else:
                resized_img = resized_img.convert("RGBA")
            save_kwargs["optimize"] = True

        elif ext == ".gif":
            # Preserve transparency for GIF
            if resized_img.mode == "RGBA":
                resized_img = resized_img.convert("P", palette=Image.Palette.ADAPTIVE)
            save_kwargs["optimize"] = True

        elif ext == ".webp":
            save_kwargs["quality"] = 90
            save_kwargs["lossless"] = resized_img.mode in ("RGBA", "LA")

        elif ext == ".bmp":
            pass  # no special options needed

        # If mode is 'P' (palette), try to preserve transparency
        if resized_img.mode == "P" and ext in (".png", ".gif"):
            if "transparency" in original_img.info:
                resized_img.info["transparency"] = original_img.info["transparency"]

        resized_img.save(out_path, **save_kwargs)

    def _update_progress(self, current, total):
        """Update progress bar from worker thread."""
        pct = (current / total) * 100
        self.root.after(0, lambda: self.progress_var.set(pct))

    def _on_processing_done(self, success, failed, errors, total):
        """Handle completion of batch processing."""
        self._set_ui_enabled(True)

        if failed:
            fail_list = "\n".join(f"  - {f}: {e}" for f, e in zip(failed, errors))
            messagebox.showwarning(
                "Processing Complete (with errors)  |  处理完成（有错误）",
                f"Succeeded: {success}/{total}\nFailed: {len(failed)}\n\n"
                f"Errors:\n{fail_list}",
            )
            self.status_label.configure(
                text=f"Done: {success}/{total} (some errors)", foreground="#c75000"
            )
        else:
            self.status_label.configure(
                text=f"All {success} image(s) processed successfully!  |  {success} 张图片处理成功！",
                foreground="#107c10",
            )
            self.progress_var.set(100)

        # Clear image cache
        if hasattr(self, "_img_cache"):
            self._img_cache.clear()

    # ──────────────────────────────────────────────────────────────────────
    #  RUN
    # ──────────────────────────────────────────────────────────────────────

    def run(self):
        self.root.mainloop()


# ═══════════════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════════════════

if __name__ == "__main__":
    app = BatchImageResizer()
    app.run()
