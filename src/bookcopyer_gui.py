# bookcopyer_gui.py
import os, sys, time, threading, queue, re
from datetime import datetime
from pathlib import Path
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import pyautogui as pg
from PIL import Image

pg.FAILSAFE = True  # flyt musen til øverste venstre hjørne for at afbryde

IMG_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"}

def natural_key(s: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r'(\d+)', s)]

def images_to_pdf(files, out_path: Path, log=lambda *_: None):
    pages = []
    for f in files:
        try:
            im = Image.open(f)
            if im.mode in ("RGBA", "P"):
                im = im.convert("RGB")
            else:
                im = im.copy()
            pages.append(im)
        except Exception as e:
            log(f"Skip {f.name}: {e}")
    if not pages:
        raise RuntimeError("No valid image files.")
    first, rest = pages[0], pages[1:]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    first.save(out_path, save_all=True, append_images=rest)
    return out_path

class BookCopyerGUI(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("BookCopyer")
        self.geometry("700x520")
        self.resizable(False, False)

        # state
        self.capture_thread = None
        self.stop_flag = threading.Event()
        self.log_q = queue.Queue()

        self.region = None  # (x, y, w, h)
        self.next_btn = None  # (x, y)

        # UI
        self.create_widgets()
        self.after(100, self.drain_log_queue)

    def create_widgets(self):
        pad = 10

        # --- Capture frame ---
        cap = ttk.LabelFrame(self, text="Auto Page Capture")
        cap.place(x=pad, y=pad, width=680, height=240)

        # Folder
        ttk.Label(cap, text="Output folder:").place(x=12, y=12)
        self.out_var = tk.StringVar(value=str(Path.cwd() / "captures"))
        out_entry = ttk.Entry(cap, textvariable=self.out_var, width=60)
        out_entry.place(x=110, y=10)
        ttk.Button(cap, text="Browse…", command=self.choose_out_folder).place(x=560, y=8)

        # Pages + Delay
        ttk.Label(cap, text="Pages:").place(x=12, y=50)
        self.pages_var = tk.StringVar(value="10")
        ttk.Entry(cap, textvariable=self.pages_var, width=8).place(x=110, y=48)

        ttk.Label(cap, text="Delay after click (sec):").place(x=200, y=50)
        self.delay_var = tk.StringVar(value="0.4")
        ttk.Entry(cap, textvariable=self.delay_var, width=8).place(x=360, y=48)

        # Region pickers
        ttk.Label(cap, text="Capture region:").place(x=12, y=88)
        ttk.Button(cap, text="Pick Top-Left", command=lambda: self.pick_corner("tl")).place(x=110, y=84)
        ttk.Button(cap, text="Pick Bottom-Right", command=lambda: self.pick_corner("br")).place(x=220, y=84)
        self.region_lbl = ttk.Label(cap, text="(not set)")
        self.region_lbl.place(x=360, y=88)

        # Next button picker
        ttk.Label(cap, text="Next-page button:").place(x=12, y=126)
        ttk.Button(cap, text="Pick Next Button", command=self.pick_next_button).place(x=110, y=122)
        self.next_lbl = ttk.Label(cap, text="(not set)")
        self.next_lbl.place(x=240, y=126)

        # Start/Stop + progress
        self.start_btn = ttk.Button(cap, text="Start Capture", command=self.start_capture)
        self.start_btn.place(x=12, y=170, width=140, height=30)
        self.stop_btn = ttk.Button(cap, text="Stop", command=self.stop_capture, state="disabled")
        self.stop_btn.place(x=160, y=170, width=80, height=30)

        self.prog = ttk.Progressbar(cap, mode="determinate", maximum=100)
        self.prog.place(x=260, y=174, width=400)

        # --- Images → PDF frame ---
        pdf = ttk.LabelFrame(self, text="Images → PDF")
        pdf.place(x=pad, y=260, width=680, height=120)

        ttk.Label(pdf, text="Source folder:").place(x=12, y=12)
        self.src_var = tk.StringVar(value=str(Path.cwd() / "captures"))
        ttk.Entry(pdf, textvariable=self.src_var, width=60).place(x=110, y=10)
        ttk.Button(pdf, text="Browse…", command=self.choose_src_folder).place(x=560, y=8)

        ttk.Button(pdf, text="Create PDF", command=self.make_pdf).place(x=12, y=50, width=140, height=30)
        self.pdf_status = ttk.Label(pdf, text="")
        self.pdf_status.place(x=170, y=55)

        # --- Log frame ---
        logf = ttk.LabelFrame(self, text="Log")
        logf.place(x=pad, y=388, width=680, height=120)
        self.log_txt = tk.Text(logf, height=5, wrap="word", state="disabled")
        self.log_txt.pack(fill="both", expand=True, padx=6, pady=6)

    # --- Helpers ---
    def log(self, msg):
        self.log_q.put(msg)

    def drain_log_queue(self):
        try:
            while True:
                msg = self.log_q.get_nowait()
                self.log_txt.configure(state="normal")
                self.log_txt.insert("end", msg + "\n")
                self.log_txt.see("end")
                self.log_txt.configure(state="disabled")
        except queue.Empty:
            pass
        self.after(100, self.drain_log_queue)

    def choose_out_folder(self):
        path = filedialog.askdirectory(initialdir=self.out_var.get() or str(Path.cwd()))
        if path:
            self.out_var.set(path)

    def choose_src_folder(self):
        path = filedialog.askdirectory(initialdir=self.src_var.get() or str(Path.cwd()))
        if path:
            self.src_var.set(path)

    def pick_corner(self, which):
        messagebox.showinfo(
            "Pick corner",
            "You have 5 seconds.\nPlace your mouse on the desired corner.\n\nTip: Move to top-left for FAILSAFE to abort."
        )
        self.after(100, lambda: threading.Thread(target=self._do_pick_corner, args=(which,), daemon=True).start())

    def _do_pick_corner(self, which):
        time.sleep(5)
        x, y = pg.position()
        if which == "tl":
            self._tl = (x, y)
        else:
            self._br = (x, y)
        # compute region if both set
        if hasattr(self, "_tl") and hasattr(self, "_br"):
            x1, y1 = self._tl
            x2, y2 = self._br
            x0, y0 = min(x1, x2), min(y1, y2)
            w, h = abs(x2 - x1), abs(y2 - y1)
            if w < 50 or h < 50:
                self.region = None
                self.region_lbl.config(text="(area too small)")
                self.log("Selected area too small (<50px).")
            else:
                self.region = (x0, y0, w, h)
                self.region_lbl.config(text=f"({x0},{y0},{w}×{h})")
                self.log(f"Region set: x={x0}, y={y0}, w={w}, h={h}")

    def pick_next_button(self):
        messagebox.showinfo(
            "Pick next",
            "You have 5 seconds.\nPlace your mouse over the 'Next page' button."
        )
        self.after(100, lambda: threading.Thread(target=self._do_pick_next, daemon=True).start())

    def _do_pick_next(self):
        time.sleep(5)
        x, y = pg.position()
        self.next_btn = (x, y)
        self.next_lbl.config(text=f"({x},{y})")
        self.log(f"Next button set: x={x}, y={y}")

    def start_capture(self):
        # validate
        try:
            total = int(self.pages_var.get())
            if total <= 0:
                raise ValueError
        except:
            messagebox.showerror("Error", "Pages must be a positive integer.")
            return
        try:
            delay = float(self.delay_var.get())
            if delay < 0:
                raise ValueError
        except:
            messagebox.showerror("Error", "Delay must be a non-negative number.")
            return
        if not self.region:
            messagebox.showerror("Error", "Capture region not set.")
            return
        if not self.next_btn:
            messagebox.showerror("Error", "Next-page button not set.")
            return
        out_dir = Path(self.out_var.get().strip() or "captures")
        out_dir.mkdir(parents=True, exist_ok=True)

        self.stop_flag.clear()
        self.start_btn.config(state="disabled")
        self.stop_btn.config(state="normal")
        self.prog.config(value=0, maximum=total)

        args = (total, delay, self.region, self.next_btn, out_dir)
        self.capture_thread = threading.Thread(target=self._capture_loop, args=args, daemon=True)
        self.capture_thread.start()

    def stop_capture(self):
        self.stop_flag.set()
        self.log("Stop requested…")

    def _capture_loop(self, total, delay, region, next_btn, out_dir: Path):
        x, y, w, h = region
        nx, ny = next_btn
        self.log("Starting in 3 seconds… make sure your viewer is on page 1.")
        time.sleep(3)
        for i in range(1, total + 1):
            if self.stop_flag.is_set():
                self.log("Stopped by user.")
                break
            img = pg.screenshot(region=(x, y, w, h))
            out = out_dir / f"page_{i:03d}.png"
            try:
                img.save(out)
                self.log(f"[{i}/{total}] Saved: {out.name}")
            except Exception as e:
                self.log(f"Save failed for {out.name}: {e}")
                break

            self.after(0, lambda val=i: self.prog.config(value=val))
            if i == total or self.stop_flag.is_set():
                continue

            try:
                pg.click(nx, ny)
            except Exception as e:
                self.log(f"Click failed: {e}")
                break
            time.sleep(delay)

        self.after(0, lambda: (self.start_btn.config(state="normal"), self.stop_btn.config(state="disabled")))
        if not self.stop_flag.is_set():
            self.log("Done.")

    def make_pdf(self):
        src = Path(self.src_var.get().strip() or ".")
        if not src.exists():
            messagebox.showerror("Error", f"Folder not found:\n{src}")
            return
        files = [p for p in src.iterdir() if p.suffix.lower() in IMG_EXT]
        files = sorted(files, key=lambda p: natural_key(p.name))
        if not files:
            messagebox.showwarning("No images", "No supported images found in the folder.")
            return
        base = src.name or "images"
        ts = datetime.now().strftime("%Y-%m-%d_%H%M")
        out_pdf = src / f"{base}_{ts}.pdf"
        try:
            path = images_to_pdf(files, out_pdf, log=self.log)
            self.pdf_status.config(text=f"Created: {path.name}")
            self.log(f"PDF created: {path}")
        except Exception as e:
            messagebox.showerror("Error", str(e))

if __name__ == "__main__":
    # Optional: safer default pause between PyAutoGUI actions
    pg.PAUSE = 0.0  # you control timing with delay field
    app = BookCopyerGUI()
    app.mainloop()
