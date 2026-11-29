import tkinter as tk
from tkinter import filedialog, ttk, scrolledtext, messagebox
import pymupdf
import cv2
import numpy as np
from PIL import Image
import pytesseract
import requests
import os
import glob
import threading
import tempfile
import webbrowser
import json

pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


class SezginApp:
    def __init__(self, root):
        self.root = root
        self.root.title("متنپرداز نسخه 1.2 ")
        self.root.geometry("980x800")
        try:
            self.root.iconbitmap("app_icon.ico")
        except Exception:
            pass

        self.pdf_path = tk.StringVar()
        self.start_page = tk.IntVar(value=1)
        self.end_page = tk.IntVar(value=1)
        self.target_lang = tk.StringVar(value="فارسی")
        self.api_key = tk.StringVar()
        self.model = tk.StringVar(value="gapgpt-gemma-26b-a4b")
        self.api_url = tk.StringVar(value="https://api.gapgpt.ir/v1/chat/completions")
        self.tesseract_path = tk.StringVar(value=pytesseract.pytesseract.tesseract_cmd)
        self.ocr_language = tk.StringVar(value="فارسی")
        self.split_mode = tk.StringVar(value="double")
        self.processed_pages_dir = tk.StringVar(value=os.path.join("output", "pages_png"))
        self.ocr_output_path = tk.StringVar(value=os.path.join("output", "ocr_output.txt"))
        self.translation_output_path = tk.StringVar(value=os.path.join("output", "translation_output.txt"))
        self.settings_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "matnpardaz_settings.json")
        self._load_settings()

        self.ocr_texts = []     
        self.page_images = []
        self.stop_event = threading.Event()
        self.current_phase = None
        self.worker_thread = None
        self.partial_output_dir = "output"
        os.makedirs(self.partial_output_dir, exist_ok=True)
        os.makedirs(self.processed_pages_dir.get(), exist_ok=True)

        self._build_ui()

        self.root.protocol("WM_DELETE_WINDOW", self._confirm_exit)
    @staticmethod
    def _bind_paste_robust(entry_widget):
        def _on_paste(event=None):
            try:
                clip = entry_widget.clipboard_get()
            except tk.TclError:
                return "break"

            try:
                try:
                    entry_widget.delete("sel.first", "sel.last")
                except tk.TclError:
                    pass
                entry_widget.insert("insert", clip)
            except tk.TclError:
                pass
            return "break"

        for seq in ("<Control-v>", "<Control-V>", "<Control-Shift-v>", "<Control-Shift-V>", "<Command-v>", "<Command-V>", "<<Paste>>"):
            entry_widget.bind(seq, _on_paste, add="+")

    def _build_ui(self):

        topbar = tk.Frame(self.root, bg="#e0e0e0", pady=4)
        topbar.pack(fill=tk.X, side=tk.TOP)

        self.btn_stop = tk.Button(topbar, text="توقف", command=self._request_stop,
                                   state=tk.DISABLED, width=10, bg="#f0c040")
        self.btn_stop.pack(side=tk.RIGHT, padx=6)

        self.btn_exit = tk.Button(topbar, text="خروج", command=self._confirm_exit,
                                   width=10, bg="#e07070")
        self.btn_exit.pack(side=tk.RIGHT, padx=6)

        self.btn_save = tk.Button(topbar, text="ذخیره متن", command=self._save_text,
                                   state=tk.DISABLED, width=12, bg="#80c080")
        self.btn_save.pack(side=tk.RIGHT, padx=6)

        self.btn_settings = tk.Button(topbar, text="تنظیمات", command=self._open_settings,
                                      width=10, bg="#c0c0e0")
        self.btn_settings.pack(side=tk.RIGHT, padx=6)

        self.lbl_global_status = tk.Label(topbar, text="آماده", fg="#333")
        self.lbl_global_status.pack(side=tk.LEFT, padx=10)


        f1 = tk.LabelFrame(self.root, text="مرحله 1: استخراج، برش صفحات دوتایی و پیش‌پردازش", padx=8, pady=8)
        f1.pack(fill=tk.X, padx=10, pady=5)

        row1 = tk.Frame(f1); row1.pack(fill=tk.X)
        tk.Entry(row1, textvariable=self.pdf_path).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 8))
        tk.Button(row1, text="انتخاب PDF", command=self._browse_pdf).pack(side=tk.LEFT)

        row2 = tk.Frame(f1); row2.pack(fill=tk.X, pady=(8, 0))
        tk.Label(row2, text="از صفحه:").pack(side=tk.LEFT)
        tk.Entry(row2, textvariable=self.start_page, width=6).pack(side=tk.LEFT, padx=(4, 16))
        tk.Label(row2, text="تا صفحه:").pack(side=tk.LEFT)
        tk.Entry(row2, textvariable=self.end_page, width=6).pack(side=tk.LEFT, padx=(4, 16))
        tk.Radiobutton(row2, text="دو برگ (چپ و راست)", variable=self.split_mode, value="double").pack(side=tk.LEFT, padx=(0, 8))
        tk.Radiobutton(row2, text="تک برگ", variable=self.split_mode, value="single").pack(side=tk.LEFT, padx=(0, 8))
        self.btn_extract = tk.Button(row2, text="شروع استخراج", command=self._start_extract)
        self.btn_extract.pack(side=tk.LEFT, padx=(0, 8))

        self.pb_extract = ttk.Progressbar(f1, orient=tk.HORIZONTAL, mode='determinate')
        self.pb_extract.pack(fill=tk.X, pady=(8, 0))
        self.lbl_extract = tk.Label(f1, text="آماده")
        self.lbl_extract.pack(anchor=tk.W)


        f2 = tk.LabelFrame(self.root, text="مرحله 2: OCR", padx=8, pady=8)
        f2.pack(fill=tk.X, padx=10, pady=5)

        self.btn_ocr = tk.Button(f2, text="شروع OCR", command=self._start_ocr, state=tk.DISABLED)
        self.btn_ocr.pack(anchor=tk.W)
        self.pb_ocr = ttk.Progressbar(f2, orient=tk.HORIZONTAL, mode='determinate')
        self.pb_ocr.pack(fill=tk.X, pady=(8, 0))
        self.lbl_ocr = tk.Label(f2, text="منتظر مرحله 1")
        self.lbl_ocr.pack(anchor=tk.W)

 
        f3 = tk.LabelFrame(self.root, text="مرحله 3: ترجمه (GapGPT API)", padx=8, pady=8)
        f3.pack(fill=tk.X, padx=10, pady=5)


        self.btn_translate = tk.Button(f3, text="شروع ترجمه", command=self._start_translate, state=tk.DISABLED)
        self.btn_translate.pack(anchor=tk.W, pady=(6, 0))
        self.pb_translate = ttk.Progressbar(f3, orient=tk.HORIZONTAL, mode='determinate')
        self.pb_translate.pack(fill=tk.X, pady=(8, 0))
        self.lbl_translate = tk.Label(f3, text="منتظر مرحله 2")
        self.lbl_translate.pack(anchor=tk.W)


        f4 = tk.LabelFrame(self.root, text="خروجی متن", padx=8, pady=8)
        f4.pack(fill=tk.BOTH, expand=True, padx=10, pady=5)
        self.output = scrolledtext.ScrolledText(f4, wrap=tk.WORD, font=("Tahoma", 10))
        self.output.pack(fill=tk.BOTH, expand=True)

    def _load_settings(self):
        """Load persisted preferences from the JSON settings file."""
        if not os.path.isfile(self.settings_path):
            return
        try:
            with open(self.settings_path, "r", encoding="utf-8") as settings_file:
                settings = json.load(settings_file)
            variables = {
                "target_lang": self.target_lang,
                "api_key": self.api_key,
                "model": self.model,
                "api_url": self.api_url,
                "tesseract_path": self.tesseract_path,
                "ocr_language": self.ocr_language,
                "split_mode": self.split_mode,
                "processed_pages_dir": self.processed_pages_dir,
                "ocr_output_path": self.ocr_output_path,
                "translation_output_path": self.translation_output_path,
            }
            for name, variable in variables.items():
                if name in settings and isinstance(settings[name], str):
                    variable.set(settings[name])
        except (OSError, json.JSONDecodeError, TypeError) as exc:
            messagebox.showwarning("تنظیمات", f"خواندن فایل تنظیمات ممکن نشد: {exc}")

    def _save_settings(self):
        """Persist current preferences as UTF-8 JSON."""
        settings = {
            "target_lang": self.target_lang.get(),
            "api_key": self.api_key.get(),
            "model": self.model.get(),
            "api_url": self.api_url.get(),
            "tesseract_path": self.tesseract_path.get(),
            "ocr_language": self.ocr_language.get(),
            "split_mode": self.split_mode.get(),
            "processed_pages_dir": self.processed_pages_dir.get(),
            "ocr_output_path": self.ocr_output_path.get(),
            "translation_output_path": self.translation_output_path.get(),
        }
        try:
            with open(self.settings_path, "w", encoding="utf-8") as settings_file:
                json.dump(settings, settings_file, ensure_ascii=False, indent=2)
            os.makedirs(self.processed_pages_dir.get(), exist_ok=True)
        except (OSError, TypeError) as exc:
            messagebox.showerror("خطا", f"ذخیره تنظیمات انجام نشد: {exc}")

    def _open_settings(self):
        window = tk.Toplevel(self.root)
        window.title("تنظیمات")
        window.transient(self.root)
        window.resizable(False, False)
        window.geometry("620x365")

        notebook = ttk.Notebook(window, height=225)
        notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=(8, 4))

        general = ttk.Frame(notebook, padding=8)
        ocr = ttk.Frame(notebook, padding=8)
        ai = ttk.Frame(notebook, padding=8)
        help_frame = ttk.Frame(notebook, padding=8)
        notebook.add(general, text="عمومی")
        notebook.add(ocr, text="OCR")
        notebook.add(ai, text="هوش مصنوعی")
        notebook.add(help_frame, text="راهنما")

        ttk.Label(general, text="زبان مقصد ترجمه:").grid(row=0, column=0, sticky=tk.W, pady=3)
        ttk.Entry(general, textvariable=self.target_lang).grid(row=0, column=1, columnspan=2, sticky=tk.EW, pady=3)
        ttk.Label(general, text="حالت صفحه:").grid(row=1, column=0, sticky=tk.W, pady=3)
        mode_frame = ttk.Frame(general)
        mode_frame.grid(row=1, column=1, columnspan=2, sticky=tk.W, pady=3)
        ttk.Radiobutton(mode_frame, text="تکی", variable=self.split_mode, value="single").pack(side=tk.LEFT, padx=(0, 12))
        ttk.Radiobutton(mode_frame, text="دوتایی", variable=self.split_mode, value="double").pack(side=tk.LEFT)

        path_rows = [
            ("مسیر صفحات پردازش‌شده:", self.processed_pages_dir, self._browse_processed_pages),
            ("مسیر فایل OCR:", self.ocr_output_path, self._browse_ocr_output),
            ("مسیر فایل ترجمه:", self.translation_output_path, self._browse_translation_output),
        ]
        for row, (label, variable, command) in enumerate(path_rows, start=2):
            ttk.Label(general, text=label).grid(row=row, column=0, sticky=tk.W, pady=3)
            ttk.Entry(general, textvariable=variable).grid(row=row, column=1, sticky=tk.EW, pady=3, padx=(4, 4))
            ttk.Button(general, text="مرور...", command=command).grid(row=row, column=2, pady=3)
        general.columnconfigure(1, weight=1)

        ttk.Label(ocr, text="مسیر Tesseract:").grid(row=0, column=0, sticky=tk.W, pady=5)
        ttk.Entry(ocr, textvariable=self.tesseract_path).grid(row=0, column=1, sticky=tk.EW, pady=5)
        ttk.Button(ocr, text="انتخاب...", command=self._browse_tesseract).grid(row=0, column=2, padx=(6, 0), pady=5)
        ttk.Label(ocr, text="زبان OCR:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.ocr_lang_combo = ttk.Combobox(
            ocr, textvariable=self.ocr_language,
            values=["فارسی", "آلمانی", "عربی", "انگلیسی"], state="readonly"
        )
        self.ocr_lang_combo.grid(row=1, column=1, columnspan=2, sticky=tk.EW, pady=5)
        ocr.columnconfigure(1, weight=1)

        ttk.Label(ai, text="API Key:").grid(row=0, column=0, sticky=tk.W, pady=5)
        settings_api_key_entry = ttk.Entry(ai, textvariable=self.api_key, show="*")
        settings_api_key_entry.grid(row=0, column=1, sticky=tk.EW, pady=5)
        self._bind_paste_robust(settings_api_key_entry)
        ttk.Label(ai, text="مدل:").grid(row=1, column=0, sticky=tk.W, pady=5)
        self.model_combo = ttk.Combobox(
            ai, textvariable=self.model,
            values=[
                "gapgpt-gemma-26b-a4b",
                "gapgpt-deepseek-v4.1-flash",
                "deepseek-v4-pro",
                "claude-sonnet-5-5",
                "gpt-6-astra",
                "gpt-6-luna",
                "qwen3.6-35b-a3b",
                "qwen3.8-flash",
            ], state="readonly"
        )
        self.model_combo.grid(row=1, column=1, sticky=tk.EW, pady=5)
        ttk.Label(ai, text="API URL:").grid(row=2, column=0, sticky=tk.W, pady=5)
        ttk.Entry(ai, textvariable=self.api_url).grid(row=2, column=1, sticky=tk.EW, pady=5)
        ai.columnconfigure(1, weight=1)

        help_text = (
            "این نرم‌افزار توسط مصطفی توحیدی‌فر توسعه یافته است.\n\n"
            "برای PDFهای دارای دو صفحه در هر تصویر، حالت دوتایی و برای یک صفحه در هر تصویر، حالت تکی را انتخاب کنید.\n\n"
            "کلید API و مدل را در تب هوش مصنوعی وارد کنید. زبان مقصد ترجمه و مسیرهای ذخیره در تب عمومی قابل تنظیم هستند."
        )
        help_box = scrolledtext.ScrolledText(help_frame, wrap=tk.WORD, font=("Tahoma", 9), height=7)
        help_box.pack(fill=tk.BOTH, expand=True)
        help_box.insert("1.0", help_text)
        help_box.config(state=tk.DISABLED)

        btn_frame = ttk.Frame(window)
        btn_frame.pack(fill=tk.X, padx=10, pady=(2, 8))
        ttk.Button(btn_frame, text="لغو", command=window.destroy, width=10).pack(side=tk.RIGHT, padx=(6, 0))
        ttk.Button(btn_frame, text="OK", command=lambda: self._save_and_close_settings(window), width=10).pack(side=tk.RIGHT)
        window.bind("<Return>", lambda _event: self._save_and_close_settings(window))
        window.bind("<Escape>", lambda _event: window.destroy())
        window.grab_set()
        window.focus_set()

    def _save_and_close_settings(self, window):
        self._save_settings()
        window.destroy()

    def _browse_tesseract(self):
        path = filedialog.askopenfilename(
            title="انتخاب tesseract.exe",
            filetypes=[("Tesseract", "tesseract.exe"), ("All files", "*.*")]
        )
        if path:
            self.tesseract_path.set(path)

    def _browse_directory(self, variable, title):
        path = filedialog.askdirectory(title=title, initialdir=variable.get() or os.getcwd())
        if path:
            variable.set(path)

    def _browse_output_file(self, variable, title, default_name):
        initial = variable.get()
        initial_dir = os.path.dirname(initial) if initial else os.getcwd()
        path = filedialog.asksaveasfilename(
            title=title, initialdir=initial_dir, initialfile=os.path.basename(initial) if initial else default_name,
            defaultextension=".txt", filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if path:
            variable.set(path)

    def _browse_processed_pages(self):
        self._browse_directory(self.processed_pages_dir, "انتخاب مسیر صفحات پردازش‌شده")

    def _browse_ocr_output(self):
        self._browse_output_file(self.ocr_output_path, "انتخاب مسیر فایل OCR", "ocr_output.txt")

    def _browse_translation_output(self):
        self._browse_output_file(self.translation_output_path, "انتخاب مسیر فایل ترجمه", "translation_output.txt")

    def _browse_pdf(self):
        path = filedialog.askopenfilename(filetypes=[("PDF", "*.pdf")])
        if path:
            self.pdf_path.set(path)

    def _set_phase(self, phase):
        """فعال/غیرفعال کردن دکمه‌ها بر اساس مرحله جاری"""
        self.current_phase = phase
        running = phase is not None
        self.btn_stop.config(state=tk.NORMAL if running else tk.DISABLED)
        self.btn_extract.config(state=tk.DISABLED if running else tk.NORMAL)
        self.btn_ocr.config(state=tk.DISABLED if running else
                            (tk.NORMAL if self.page_images else tk.DISABLED))
        self.btn_translate.config(state=tk.DISABLED if running else
                                  (tk.NORMAL if self.ocr_texts else tk.DISABLED))
        if running:
            self.lbl_global_status.config(text=f"در حال اجرا: {phase}")
        else:
            self.lbl_global_status.config(text="آماده")

    def _write_configured_text(self, path, content):
        """Write generated OCR/translation output to its configured file."""
        path = path.strip()
        if not path:
            return
        parent = os.path.dirname(os.path.abspath(path))
        os.makedirs(parent, exist_ok=True)
        with open(path, "w", encoding="utf-8") as output_file:
            output_file.write(content)

    def _save_partial(self, filename, content):
        path = os.path.join(self.partial_output_dir, filename)
        with open(path, "w", encoding="utf-8") as f:
            f.write(content)
        return path


    def _start_extract(self):
        path = self.pdf_path.get().strip()
        if not path:
            messagebox.showwarning("خطا", "لطفاً ابتدا فایل PDF را انتخاب کنید.")
            return
        try:
            start = self.start_page.get()
            end = self.end_page.get()
        except tk.TclError:
            messagebox.showwarning("خطا", "شماره صفحات معتبر نیست.")
            return
        if end < start:
            messagebox.showwarning("خطا", "صفحه پایانی نباید کمتر از صفحه شروع باشد.")
            return

        self.stop_event.clear()
        self._set_phase("extract")
        self.page_images = []
        self.worker_thread = threading.Thread(
            target=self._extract_worker, args=(path, start, end), daemon=True)
        self.worker_thread.start()

    def _extract_worker(self, path, start, end):
        try:
            doc = pymupdf.open(path)
            start_idx = max(0, start - 1)
            end_idx = min(end, doc.page_count)
            total_pages = end_idx - start_idx

            split_mode = self.split_mode.get()
            total_halves = total_pages * (2 if split_mode == "double" else 1)
            self.root.after(0, lambda: self.pb_extract.config(maximum=total_halves, value=0))

            out_dir = self.processed_pages_dir.get().strip() or os.path.join(self.partial_output_dir, "pages_png")
            os.makedirs(out_dir, exist_ok=True)
            counter = 0

            for pno in range(start_idx, end_idx):
                if self.stop_event.is_set():
                    break
                page = doc[pno]
                pix = page.get_pixmap(dpi=250)
                img_path_raw = os.path.join(out_dir, f"_raw_{pno+1:04d}.png")
                pix.save(img_path_raw)

                img = cv2.imread(img_path_raw, cv2.IMREAD_GRAYSCALE)
                h, w = img.shape[:2]
                mid = w // 2

                halves = [img[:, :mid], img[:, mid:]] if split_mode == "double" else [img]

                for side_idx, half in enumerate(halves):
                    if self.stop_event.is_set():
                        break
                    processed = self._preprocess(half)
                    counter += 1
                    img_out = os.path.join(out_dir, f"page_{counter:04d}.png")
                    cv2.imwrite(img_out, processed)
                    self.page_images.append(img_out)
                    self.root.after(0, lambda v=counter: self._update_extract(v))


                try:
                    os.remove(img_path_raw)
                except OSError:
                    pass

            doc.close()

            if self.stop_event.is_set():
                partial_info = self._save_partial(
                    "partial_extract.txt",
                    "\n".join(self.page_images)
                )
                self.root.after(0, lambda: self.lbl_extract.config(
                    text=f"متوقف شد. {counter} صفحه استخراج شد. فهرست: {partial_info}"))
            else:
                self.root.after(0, lambda: self.lbl_extract.config(
                    text=f"استخراج کامل شد ({counter} نیم‌صفحه)"))
        except Exception as e:
            self.root.after(0, lambda: self.lbl_extract.config(text=f"خطا: {e}"))
        finally:
            self.root.after(0, self._extract_done)

    def _preprocess(self, gray):
        """حذف نویز، آستانه‌گذاری و برش حاشیه"""

        _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
 
        bw = cv2.medianBlur(bw, 3)

        coords = cv2.findNonZero(255 - bw)
        if coords is not None:
            x, y, w, h = cv2.boundingRect(coords)
            pad = 15
            x0 = max(0, x - pad)
            y0 = max(0, y - pad)
            x1 = min(bw.shape[1], x + w + pad)
            y1 = min(bw.shape[0], y + h + pad)
            bw = bw[y0:y1, x0:x1]
        return bw

    def _update_extract(self, val):
        self.pb_extract['value'] = val
        self.lbl_extract.config(text=f"استخراج: {val}/{self.pb_extract['maximum']}")

    def _extract_done(self):
        self._set_phase(None)
        if self.page_images:
            self.btn_ocr.config(state=tk.NORMAL)


    def _start_ocr(self):
        if not self.page_images:
            messagebox.showwarning("خطا", "ابتدا مرحله استخراج را اجرا کنید.")
            return
        self.stop_event.clear()
        self._set_phase("ocr")
        self.ocr_texts = []
        self.worker_thread = threading.Thread(target=self._ocr_worker, daemon=True)
        self.worker_thread.start()

    def _ocr_worker(self):
        total = len(self.page_images)
        self.root.after(0, lambda: self.pb_ocr.config(maximum=total, value=0))
        try:
            for i, f in enumerate(self.page_images):
                if self.stop_event.is_set():
                    break
                img = Image.open(f)
                pytesseract.pytesseract.tesseract_cmd = self.tesseract_path.get().strip()
                lang_display = self.ocr_language.get().strip()
                lang_map = {"فارسی": "fas", "آلمانی": "deu", "عربی": "ara", "انگلیسی": "eng"}
                lang_code = lang_map.get(lang_display, lang_display)
                text = pytesseract.image_to_string(img, lang=lang_code)
                self.ocr_texts.append(text)
                self.root.after(0, lambda v=i+1: self._update_ocr(v, total))

            full = "\n\n--- صفحه بعد ---\n\n".join(self.ocr_texts)
            self._write_configured_text(self.ocr_output_path.get(), full)

            if self.stop_event.is_set():
                path = self._save_partial("partial_ocr.txt", full)
                self.root.after(0, lambda: self.lbl_ocr.config(
                    text=f"متوقف شد. {len(self.ocr_texts)}/{total} صفحه OCR شد. ذخیره: {path}"))
                self.root.after(0, lambda: self._show_text(full))
            else:
                self.root.after(0, lambda: self.lbl_ocr.config(text="OCR کامل شد"))
                self.root.after(0, lambda: self._show_text(full))
        except Exception as e:
            self.root.after(0, lambda: self.lbl_ocr.config(text=f"خطا: {e}"))
        finally:
            self.root.after(0, self._ocr_done)

    def _update_ocr(self, val, total):
        self.pb_ocr['value'] = val
        self.lbl_ocr.config(text=f"OCR: {val}/{total}")

    def _ocr_done(self):
        self._set_phase(None)
        if self.ocr_texts:
            self.btn_translate.config(state=tk.NORMAL)
            self.btn_save.config(state=tk.NORMAL)


    def _start_translate(self):
        key = self.api_key.get().strip()
        if not key:
            messagebox.showwarning("خطا", "لطفاً API Key را وارد کنید.")
            return
        if not self.ocr_texts:
            messagebox.showwarning("خطا", "ابتدا مرحله OCR را اجرا کنید.")
            return
        self.stop_event.clear()
        self._set_phase("translate")
        self.worker_thread = threading.Thread(
            target=self._translate_worker, args=(key,), daemon=True)
        self.worker_thread.start()

    def _translate_worker(self, api_key):
        full = "\n\n".join(self.ocr_texts)

        chunks = [full[i:i+3000] for i in range(0, len(full), 3000)]
        ocr_lang_name = self.ocr_language.get()
        total = len(chunks)
        self.root.after(0, lambda: self.pb_translate.config(maximum=total, value=0))
        translated = []
        try:
            for i, chunk in enumerate(chunks):
                if self.stop_event.is_set():
                    break
                try:
                    api_url = self.api_url.get().strip()
                    if "gapgpt.app" in api_url.lower():
                        api_url = "https://api.gapgpt.ir/v1/chat/completions"
                        self.api_url.set(api_url)
                    if not api_url:
                        api_url = "https://api.gapgpt.ir/v1/chat/completions"
                        self.api_url.set(api_url)

                    resp = requests.post(
                        api_url,
                        headers={
                            "Authorization": f"Bearer {api_key}",
                            "Content-Type": "application/json"
                        },
                        json={
                            "model": self.model.get().strip(),
                            "messages": [{
                                "role": "user",
                                "content": f"این متن {ocr_lang_name} را به {self.target_lang.get()} روان و دقیق ترجمه کن:\n\n{chunk}"
                            }]
                        },
                        timeout=120
                    )
                    try:
                        resp.raise_for_status()
                    except requests.HTTPError as exc:
                        body = (resp.text or "").strip().replace("\n", " ")[:500]
                        detail = f"; پاسخ سرور: {body}" if body else ""
                        raise RuntimeError(f"خطای HTTP {resp.status_code}{detail}") from exc

                    try:
                        data = resp.json()
                    except (ValueError, json.JSONDecodeError) as exc:
                        content_type = resp.headers.get("Content-Type", "نامشخص")
                        preview = (resp.text or "").strip().replace("\n", " ")[:200]
                        raise RuntimeError(
                            f"پاسخ API JSON معتبر نیست (Content-Type: {content_type}); "
                            f"نمونه پاسخ: {preview or 'خالی'}"
                        ) from exc

                    if not isinstance(data, dict):
                        raise RuntimeError("ساختار پاسخ API نامعتبر است: بدنه باید یک شیء JSON باشد.")
                    if data.get("error"):
                        error = data["error"]
                        if isinstance(error, dict):
                            error = error.get("message") or str(error)
                        raise RuntimeError(f"API خطا برگرداند: {error}")
                    choices = data.get("choices")
                    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
                        raise RuntimeError("ساختار پاسخ API نامعتبر است: فیلد choices وجود ندارد یا خالی است.")
                    message = choices[0].get("message")
                    content = message.get("content") if isinstance(message, dict) else None
                    if not isinstance(content, str) or not content.strip():
                        raise RuntimeError("ساختار پاسخ API نامعتبر است: متن choices[0].message.content موجود نیست.")
                    translated.append(content)
                except Exception as e:
                    translated.append(f"[خطای ترجمه بخش {i+1}: {e}]")
                self.root.after(0, lambda v=i+1: self._update_translate(v, total))

            result = "\n\n".join(translated)
            self._write_configured_text(self.translation_output_path.get(), result)

            if self.stop_event.is_set():
                path = self._save_partial("partial_translate.txt", result)
                self.root.after(0, lambda: self.lbl_translate.config(
                    text=f"متوقف شد. {len(translated)}/{total} بخش ترجمه شد. ذخیره: {path}"))
                self.root.after(0, lambda: self._show_text(result))
            else:
                self.root.after(0, lambda: self.lbl_translate.config(text="ترجمه کامل شد"))
                self.root.after(0, lambda: self._show_text(result))
        except Exception as e:
            self.root.after(0, lambda: self.lbl_translate.config(text=f"خطا: {e}"))
        finally:
            self.root.after(0, self._translate_done)

    def _update_translate(self, val, total):
        self.pb_translate['value'] = val
        self.lbl_translate.config(text=f"ترجمه: {val}/{total}")

    def _translate_done(self):
        self._set_phase(None)
        self.btn_save.config(state=tk.NORMAL)

    def _show_text(self, text):
        self.output.delete("1.0", tk.END)
        self.output.insert(tk.END, text)
        self.btn_save.config(state=tk.NORMAL)

    def _save_text(self):
        content = self.output.get("1.0", tk.END).strip()
        if not content:
            messagebox.showinfo("اطلاع", "متنی برای ذخیره وجود ندارد.")
            return
        filepath = filedialog.asksaveasfilename(
            defaultextension=".txt",
            filetypes=[("Text files", "*.txt"), ("All files", "*.*")]
        )
        if filepath:
            try:
                with open(filepath, "w", encoding="utf-8") as f:
                    f.write(content)
                messagebox.showinfo("ذخیره شد", f"متن در مسیر زیر ذخیره شد:\n{filepath}")
            except Exception as e:
                messagebox.showerror("خطا", f"ذخیره ناموفق: {e}")

    def _request_stop(self):
        if not self.current_phase:
            return
        phase_fa = {"extract": "استخراج", "ocr": "OCR", "translate": "ترجمه"}.get(
            self.current_phase, self.current_phase)
        if messagebox.askyesno(
            "تأیید توقف",
            f"مرحله {phase_fa} در حال اجراست.\nآیا مطمئن هستید که می‌خواهید متوقف کنید؟\n"
            f"داده‌های پردازش شده ذخیره خواهند شد."
        ):
            self.stop_event.set()
            self.lbl_global_status.config(text="در حال توقف، لطفاً صبر کنید...")
            self.btn_stop.config(state=tk.DISABLED)

    def _confirm_exit(self):
        if self.current_phase:
            msg = ("یک عملیات در حال اجراست.\n"
                   "با خروج، عملیات متوقف شده و داده‌های پردازش‌شده ذخیره می‌شوند.\n"
                   "آیا مطمئن هستید؟")
        else:
            msg = "آیا مطمئن هستید که می‌خواهید از برنامه خارج شوید؟"
        if messagebox.askyesno("تأیید خروج", msg):
            if self.current_phase:
                self.stop_event.set()
                if self.worker_thread and self.worker_thread.is_alive():
                    self.worker_thread.join(timeout=15)
            self.root.destroy()


if __name__ == "__main__":
    root = tk.Tk()
    app = SezginApp(root)
    root.mainloop()
