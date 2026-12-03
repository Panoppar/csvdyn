"""Tkinter presenter. Contains layout/widget code only -- every decision
(which rule matched, whether to hash, whether policy passed) is made in
controller.py / policy.py / transform.py, never here.

Flow (spec section 4):
  select file -> show detected rule + post-transform preview only
  -> one button "แปลงไฟล์" -> progress bar -> summary (rows in/out/rejected)
  -> button "เปิดโฟลเดอร์ผลลัพธ์"
"""

from __future__ import annotations

import os
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from . import __version__
from .config import RuleSet, load_ruleset
from .controller import PreviewResult, ProcessOutcome, build_preview, default_output_dir, process_file
from .history import ConversionHistory, default_history_path

try:
    from tkinterdnd2 import DND_FILES, TkinterDnD

    _DND_AVAILABLE = True
except ImportError:
    _DND_AVAILABLE = False

FONT_NORMAL = ("Tahoma", 12)
FONT_HEADER = ("Tahoma", 14, "bold")


def _parse_dnd_file_list(data: str) -> list[str]:
    """Parses tkinterdnd2's DND_FILES event.data: a space-separated list
    where any path containing a space is wrapped in {curly braces}.

    Deliberately does NOT use self.root.tk.splitlist() here: Tcl's list
    parser treats backslash as an escape character, so a raw Windows path
    like "C:\\Users\\foo\\bar.csv" gets silently corrupted (backslashes
    dropped, characters merged) when run through it. This parser only
    looks for brace boundaries and whitespace, never touching backslashes.
    """
    paths: list[str] = []
    rest = data.strip()
    while rest:
        if rest.startswith("{"):
            end = rest.find("}")
            if end == -1:
                paths.append(rest[1:])
                break
            paths.append(rest[1:end])
            rest = rest[end + 1 :].lstrip()
        else:
            space_idx = rest.find(" ")
            if space_idx == -1:
                paths.append(rest)
                break
            paths.append(rest[:space_idx])
            rest = rest[space_idx + 1 :].lstrip()
    return paths


class CsvdynApp:
    def __init__(self) -> None:
        self.ruleset: RuleSet = load_ruleset()
        self.history = ConversionHistory.load(default_history_path())
        self.output_dir = default_output_dir()

        self.root = TkinterDnD.Tk() if _DND_AVAILABLE else tk.Tk()
        self.root.title(f"csvdyn - โปรแกรมแปลงไฟล์ CSV (v{__version__})")
        self.root.geometry("640x520")

        self._queue: "queue.Queue" = queue.Queue()
        self._file_queue: list[Path] = []
        self._cancel_requested = False

        self._build_widgets()

    # ---- widget construction -------------------------------------------------

    def _build_widgets(self) -> None:
        pad = {"padx": 12, "pady": 8}

        header = tk.Label(self.root, text="csvdyn", font=FONT_HEADER)
        header.pack(anchor="w", **pad)

        self.drop_frame = tk.Frame(self.root, bg="#eef3f8", height=90, relief="groove", bd=2)
        self.drop_frame.pack(fill="x", **pad)
        drop_label_text = (
            "ลากไฟล์ CSV มาวางที่นี่ หรือกดปุ่มด้านล่าง" if _DND_AVAILABLE else "กดปุ่มด้านล่างเพื่อเลือกไฟล์ CSV"
        )
        self.drop_label = tk.Label(self.drop_frame, text=drop_label_text, font=FONT_NORMAL, bg="#eef3f8")
        self.drop_label.pack(expand=True)

        if _DND_AVAILABLE:
            self.drop_frame.drop_target_register(DND_FILES)
            self.drop_frame.dnd_bind("<<Drop>>", self._on_drop)

        pick_btn = tk.Button(self.root, text="เลือกไฟล์ CSV...", font=FONT_NORMAL, command=self._on_pick_file)
        pick_btn.pack(anchor="w", **pad)

        self.status_label = tk.Label(self.root, text="ยังไม่ได้เลือกไฟล์", font=FONT_NORMAL, fg="#555")
        self.status_label.pack(anchor="w", **pad)

        self.preview_box = tk.Text(self.root, height=8, font=("Consolas", 10), state="disabled")
        self.preview_box.pack(fill="both", expand=True, **pad)

        action_frame = tk.Frame(self.root)
        action_frame.pack(fill="x", **pad)

        self.transform_btn = tk.Button(
            action_frame, text="แปลงไฟล์", font=FONT_NORMAL, state="disabled", command=self._on_transform_click
        )
        self.transform_btn.pack(side="left")

        self.cancel_btn = tk.Button(
            action_frame, text="ยกเลิก", font=FONT_NORMAL, state="disabled", command=self._on_cancel_click
        )
        self.cancel_btn.pack(side="left", padx=8)

        self.open_folder_btn = tk.Button(
            action_frame, text="เปิดโฟลเดอร์ผลลัพธ์", font=FONT_NORMAL, command=self._open_output_folder
        )
        self.open_folder_btn.pack(side="left", padx=8)

        self.open_rejects_btn = tk.Button(
            action_frame,
            text="เปิดรายงานแถวที่มีปัญหา",
            font=FONT_NORMAL,
            state="disabled",
            command=self._open_rejects_report,
        )
        self.open_rejects_btn.pack(side="left", padx=8)

        self.progress = ttk.Progressbar(self.root, mode="determinate", maximum=100)
        self.progress.pack(fill="x", **pad)

        version_label = tk.Label(self.root, text=f"เวอร์ชัน {__version__}", font=("Tahoma", 9), fg="#888")
        version_label.pack(anchor="e", padx=12, pady=(0, 8))

        self._last_rejects_path: Path | None = None
        self._pending_previews: dict[Path, PreviewResult] = {}

    # ---- selection -------------------------------------------------------

    def _on_drop(self, event) -> None:
        paths = _parse_dnd_file_list(event.data)
        self._queue_files([Path(p) for p in paths if p.lower().endswith(".csv")])

    def _on_pick_file(self) -> None:
        paths = filedialog.askopenfilenames(title="เลือกไฟล์ CSV", filetypes=[("CSV files", "*.csv")])
        if paths:
            self._queue_files([Path(p) for p in paths])

    def _queue_files(self, paths: list[Path]) -> None:
        if not paths:
            return
        self._file_queue = paths
        first = paths[0]
        preview = build_preview(first, self.ruleset, self.history)
        self._pending_previews[first] = preview
        self._render_preview(first, preview, total=len(paths))

    def _render_preview(self, path: Path, preview: PreviewResult, total: int) -> None:
        self.preview_box.configure(state="normal")
        self.preview_box.delete("1.0", "end")

        if not preview.matched:
            self.status_label.configure(text=f"ไม่สามารถแปลงไฟล์ {path.name} ได้")
            self.preview_box.insert("end", f"[{preview.error_code}] {preview.error_message_th}")
            self.preview_box.configure(state="disabled")
            self.transform_btn.configure(state="disabled")
            return

        suffix = f" (และอีก {total - 1} ไฟล์ในคิว)" if total > 1 else ""
        warn = "\n\n*** ไฟล์นี้เคยถูกแปลงไปแล้วก่อนหน้านี้ ***" if preview.already_processed_before else ""
        self.status_label.configure(text=f"พบรูปแบบ: {preview.rule_name} - {path.name}{suffix}")
        self.preview_box.insert("end", "ตัวอย่างผลลัพธ์หลังแปลง (5 แถวแรก):\n\n")
        for row in preview.preview_rows:
            self.preview_box.insert("end", str(row) + "\n")
        self.preview_box.insert("end", warn)
        self.preview_box.configure(state="disabled")
        self.transform_btn.configure(state="normal")

    # ---- transform ---------------------------------------------------------

    def _on_transform_click(self) -> None:
        if not self._file_queue:
            return
        self.transform_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self._cancel_requested = False
        self.progress["value"] = 0

        thread = threading.Thread(target=self._run_processing_thread, daemon=True)
        thread.start()
        self.root.after(100, self._poll_queue)

    def _on_cancel_click(self) -> None:
        self._cancel_requested = True
        self.cancel_btn.configure(state="disabled")

    def _run_processing_thread(self) -> None:
        total = len(self._file_queue)
        outcomes: list[ProcessOutcome] = []
        for i, path in enumerate(self._file_queue, start=1):
            if self._cancel_requested:
                break
            outcome = process_file(path, self.ruleset, self.output_dir, self.history)
            outcomes.append(outcome)
            self._queue.put(("progress", int(i / total * 100)))
        self._queue.put(("done", outcomes))

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, payload = self._queue.get_nowait()
                if kind == "progress":
                    self.progress["value"] = payload
                elif kind == "done":
                    self._on_processing_done(payload)
                    return
        except queue.Empty:
            pass
        self.root.after(100, self._poll_queue)

    def _on_processing_done(self, outcomes: list[ProcessOutcome]) -> None:
        self.cancel_btn.configure(state="disabled")
        self.transform_btn.configure(state="disabled")

        total_in = sum(o.rows_in for o in outcomes)
        total_out = sum(o.rows_out for o in outcomes)
        total_rejected = sum(o.rows_rejected for o in outcomes)
        failures = [o for o in outcomes if not o.success]

        self.preview_box.configure(state="normal")
        self.preview_box.delete("1.0", "end")

        if failures:
            first_fail = failures[0]
            self.status_label.configure(text=f"เกิดข้อผิดพลาด [{first_fail.error_code}]")
            self.preview_box.insert("end", f"{first_fail.error_message_th}\n\nรหัสข้อผิดพลาด: {first_fail.error_code}")
        else:
            self.status_label.configure(text="แปลงไฟล์เสร็จสิ้น")
            self.preview_box.insert(
                "end",
                f"สรุปผล:\nแถวเข้า: {total_in}\nแถวออก: {total_out}\nแถวที่ตีกลับ: {total_rejected}",
            )

        self.preview_box.configure(state="disabled")

        last_released = next((o.released for o in reversed(outcomes) if o.released), None)
        if last_released and last_released.rejects_csv_path:
            self._last_rejects_path = last_released.rejects_csv_path
            self.open_rejects_btn.configure(state="normal")

        self._file_queue = []

    # ---- folder / report shortcuts ---------------------------------------

    def _open_output_folder(self) -> None:
        self.output_dir.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            os.startfile(str(self.output_dir))  # noqa: S606
        else:
            subprocess.run(["xdg-open", str(self.output_dir)], check=False)

    def _open_rejects_report(self) -> None:
        if self._last_rejects_path and self._last_rejects_path.exists():
            if sys.platform == "win32":
                os.startfile(str(self._last_rejects_path))  # noqa: S606
            else:
                subprocess.run(["xdg-open", str(self._last_rejects_path)], check=False)
        else:
            messagebox.showinfo("csvdyn", "ไม่มีรายงานแถวที่มีปัญหา")

    def run(self) -> None:
        self.root.mainloop()


def main() -> None:
    app = CsvdynApp()
    app.run()


if __name__ == "__main__":
    main()
