"""Lat/Lng to Address - dashboard for importing CSV and exporting results."""

import os
import threading
import tkinter as tk
from datetime import datetime
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from csv_handler import read_coordinates, write_results
from geocode_service import GeocodeResult, geocode_coordinates, get_api_key_from_env


APP_DIR = Path(__file__).resolve().parent
DEFAULT_OUTPUT_NAME = "geocoded_addresses.xlsx"


class GeocodeApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("Google Maps Address Dashboard")
        self.geometry("780x580")
        self.minsize(680, 520)
        self.configure(bg="#f0f2f5")

        self.input_path = tk.StringVar()
        self.output_path = tk.StringVar(value=str(APP_DIR / DEFAULT_OUTPUT_NAME))
        self.api_key = tk.StringVar(value=get_api_key_from_env() or "")
        self.use_scraping = tk.BooleanVar(value=True)
        self.import_status = tk.StringVar(value="No file selected")
        self.export_status = tk.StringVar(value="Default output folder")
        self.dashboard_status = tk.StringVar(value="Ready — import a CSV to begin.")
        self.is_running = False
        self.imported_count = 0

        self._build_ui()

    def _build_ui(self) -> None:
        style = ttk.Style()
        style.configure("Dashboard.TFrame", background="#f0f2f5")
        style.configure("Card.TLabelframe", background="#ffffff")
        style.configure("Card.TLabelframe.Label", font=("Segoe UI", 10, "bold"))
        style.configure("Header.TLabel", font=("Segoe UI", 16, "bold"), background="#f0f2f5")
        style.configure("Subheader.TLabel", font=("Segoe UI", 10), background="#f0f2f5", foreground="#555555")
        style.configure("StatusBanner.TLabel", font=("Segoe UI", 11), padding=10)
        style.configure("Action.TButton", font=("Segoe UI", 10), padding=(12, 8))
        style.configure("Primary.TButton", font=("Segoe UI", 11, "bold"), padding=(16, 10))

        root = ttk.Frame(self, style="Dashboard.TFrame", padding=16)
        root.pack(fill="both", expand=True)

        ttk.Label(root, text="Google Maps Address Dashboard", style="Header.TLabel").pack(anchor="w")
        ttk.Label(
            root,
            text="Import coordinates, process them, and export addresses with clickable map links.",
            style="Subheader.TLabel",
        ).pack(anchor="w", pady=(0, 16))

        self.status_banner = tk.Label(
            root,
            textvariable=self.dashboard_status,
            font=("Segoe UI", 11),
            bg="#e8eaed",
            fg="#202124",
            anchor="w",
            padx=14,
            pady=12,
            relief="flat",
        )
        self.status_banner.pack(fill="x", pady=(0, 16))

        cards = ttk.Frame(root, style="Dashboard.TFrame")
        cards.pack(fill="x", pady=(0, 12))
        cards.columnconfigure(0, weight=1)
        cards.columnconfigure(1, weight=1)

        import_card = ttk.LabelFrame(cards, text="  Step 1 — Import  ", style="Card.TLabelframe", padding=14)
        import_card.grid(row=0, column=0, sticky="nsew", padx=(0, 8))

        ttk.Button(
            import_card,
            text="Choose Import File",
            style="Action.TButton",
            command=self._import_file,
        ).pack(fill="x", pady=(0, 10))

        ttk.Label(import_card, textvariable=self.input_path, wraplength=300, foreground="#1a73e8").pack(
            anchor="w", pady=(0, 6)
        )
        ttk.Label(import_card, textvariable=self.import_status, foreground="#5f6368").pack(anchor="w")

        export_card = ttk.LabelFrame(cards, text="  Step 2 — Export Location  ", style="Card.TLabelframe", padding=14)
        export_card.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        ttk.Button(
            export_card,
            text="Choose Export Location",
            style="Action.TButton",
            command=self._choose_export,
        ).pack(fill="x", pady=(0, 10))

        ttk.Label(export_card, textvariable=self.output_path, wraplength=300, foreground="#1a73e8").pack(
            anchor="w", pady=(0, 6)
        )
        ttk.Label(export_card, textvariable=self.export_status, foreground="#5f6368").pack(anchor="w")

        action_frame = ttk.Frame(root, style="Dashboard.TFrame")
        action_frame.pack(fill="x", pady=(4, 12))

        self.run_button = ttk.Button(
            action_frame,
            text="Process & Export",
            style="Primary.TButton",
            command=self._start_processing,
        )
        self.run_button.pack(side="left")

        self.open_output_button = ttk.Button(
            action_frame,
            text="Open Output Folder",
            style="Action.TButton",
            command=self._open_output_folder,
            state="disabled",
        )
        self.open_output_button.pack(side="left", padx=(10, 0))

        self.progress = ttk.Progressbar(root, mode="indeterminate")
        self.progress.pack(fill="x", pady=(0, 12))

        options_frame = ttk.LabelFrame(root, text="Options", style="Card.TLabelframe", padding=12)
        options_frame.pack(fill="x", pady=(0, 12))
        options_frame.columnconfigure(1, weight=1)

        ttk.Label(options_frame, text="Google Maps API Key (optional):").grid(
            row=0, column=0, sticky="w", padx=4, pady=4
        )
        ttk.Entry(options_frame, textvariable=self.api_key, show="*").grid(
            row=0, column=1, sticky="ew", padx=4, pady=4
        )
        ttk.Checkbutton(
            options_frame,
            text="Scrape Google Maps when no API key is set",
            variable=self.use_scraping,
        ).grid(row=1, column=0, columnspan=2, sticky="w", padx=4, pady=4)

        log_frame = ttk.LabelFrame(root, text="Activity Log", style="Card.TLabelframe", padding=8)
        log_frame.pack(fill="both", expand=True)

        self.log_text = tk.Text(log_frame, height=10, wrap="word", state="disabled", relief="flat")
        self.log_text.pack(side="left", fill="both", expand=True)

        scrollbar = ttk.Scrollbar(log_frame, command=self.log_text.yview)
        scrollbar.pack(side="right", fill="y")
        self.log_text.configure(yscrollcommand=scrollbar.set)

    def _set_banner(self, message: str, kind: str = "neutral") -> None:
        colors = {
            "neutral": ("#e8eaed", "#202124"),
            "working": ("#e8f0fe", "#174ea6"),
            "success": ("#e6f4ea", "#137333"),
            "error": ("#fce8e6", "#c5221f"),
        }
        bg, fg = colors.get(kind, colors["neutral"])
        self.dashboard_status.set(message)
        self.status_banner.configure(bg=bg, fg=fg)

    def _import_file(self) -> None:
        path = filedialog.askopenfilename(
            title="Choose CSV file to import",
            filetypes=[("CSV files", "*.csv"), ("All files", "*.*")],
            initialdir=str(APP_DIR),
        )
        if not path:
            return

        try:
            coordinates = list(read_coordinates(Path(path)))
            if not coordinates:
                raise ValueError("No valid coordinates found in this file.")

            self.input_path.set(path)
            self.imported_count = len(coordinates)
            filename = Path(path).name
            self.import_status.set(f"Imported {self.imported_count} coordinate(s) from {filename}")
            self._set_banner(f"Import complete — {self.imported_count} row(s) ready to process.", "success")
            self._log(f"Imported: {path}")
            self._log(f"Found {self.imported_count} coordinate(s).")

            if self.output_path.get().endswith(DEFAULT_OUTPUT_NAME) or not self.output_path.get().strip():
                stem = Path(path).stem
                timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                suggested = APP_DIR / f"{stem}_geocoded_{timestamp}.xlsx"
                self.output_path.set(str(suggested))
                self.export_status.set("Suggested export name updated from import file")
        except Exception as exc:
            self.import_status.set("Import failed")
            self._set_banner(f"Import failed: {exc}", "error")
            messagebox.showerror("Import failed", str(exc))

    def _choose_export(self) -> None:
        initial = self.output_path.get().strip() or str(APP_DIR / DEFAULT_OUTPUT_NAME)
        path = filedialog.asksaveasfilename(
            title="Choose export location",
            defaultextension=".xlsx",
            initialfile=Path(initial).name,
            initialdir=str(Path(initial).parent if Path(initial).parent.exists() else APP_DIR),
            filetypes=[("Excel files", "*.xlsx"), ("CSV files", "*.csv"), ("All files", "*.*")],
        )
        if not path:
            return

        self.output_path.set(path)
        self.export_status.set(f"Output will be saved to {Path(path).parent}")
        self._set_banner(f"Export location set: {Path(path).name}", "neutral")
        self._log(f"Export location: {path}")

    def _open_output_folder(self) -> None:
        output = Path(self.output_path.get().strip())
        folder = output.parent if output.parent.exists() else APP_DIR
        os.startfile(folder)

    def _log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert("end", message + "\n")
        self.log_text.see("end")
        self.log_text.configure(state="disabled")

    def _start_processing(self) -> None:
        if self.is_running:
            return

        input_path = Path(self.input_path.get().strip())
        output_path = Path(self.output_path.get().strip())

        if not input_path.exists():
            messagebox.showwarning(
                "No import file",
                "Please click 'Choose Import File' and select a CSV with latitude and longitude.",
            )
            self._set_banner("Select an import file before processing.", "error")
            return

        if not output_path.parent.exists():
            messagebox.showerror("Invalid export location", "The export folder does not exist.")
            return

        api_key = self.api_key.get().strip() or None
        use_scraping = self.use_scraping.get()

        self.is_running = True
        self.run_button.configure(state="disabled")
        self.open_output_button.configure(state="disabled")
        self.progress.start(12)
        self._set_banner("Processing… this may take a few seconds per row.", "working")
        self._log("Starting geocoding...")

        thread = threading.Thread(
            target=self._process,
            args=(input_path, output_path, api_key, use_scraping),
            daemon=True,
        )
        thread.start()

    def _process(
        self,
        input_path: Path,
        output_path: Path,
        api_key: str | None,
        use_scraping: bool,
    ) -> None:
        try:
            coordinates = list(read_coordinates(input_path))
            if not coordinates:
                raise ValueError("No valid coordinates found in the CSV.")

            self.after(0, lambda: self._log(f"Processing {len(coordinates)} coordinate(s)..."))

            def progress(index: int, total: int, result: GeocodeResult) -> None:
                msg = f"[{index}/{total}] {result.latitude}, {result.longitude}"
                done = f"  -> {result.address} ({result.source})"
                status = f"Processing row {index} of {total}..."
                self.after(0, lambda m=msg: self._log(m))
                self.after(0, lambda m=done: self._log(m))
                self.after(0, lambda m=status: self._set_banner(m, "working"))

            results = geocode_coordinates(
                iter(coordinates),
                api_key=api_key,
                use_scraping=use_scraping,
                delay_seconds=1.5 if use_scraping else 0.2,
                on_progress=progress,
            )

            write_results(output_path, results)

            done_message = f"Done! Exported {len(results)} address(es) to {output_path.name}"
            self.after(0, lambda: self._log(done_message))
            self.after(0, lambda: self._log(f"Full path: {output_path}"))
            self.after(0, lambda: self._set_banner(done_message, "success"))
            self.after(0, lambda: self.open_output_button.configure(state="normal"))
            self.after(
                0,
                lambda: messagebox.showinfo(
                    "Processing complete",
                    f"All done!\n\n"
                    f"Exported {len(results)} row(s) to:\n{output_path}\n\n"
                    f"Open the file in Excel and click the Google Maps links.",
                ),
            )
        except Exception as exc:
            error_msg = str(exc)
            self.after(0, lambda: self._log(f"Error: {error_msg}"))
            self.after(0, lambda: self._set_banner(f"Failed: {error_msg}", "error"))
            self.after(0, lambda: messagebox.showerror("Processing failed", error_msg))
        finally:
            self.after(0, self._finish_processing)

    def _finish_processing(self) -> None:
        self.is_running = False
        self.run_button.configure(state="normal")
        self.progress.stop()


def main() -> None:
    app = GeocodeApp()
    app.mainloop()


if __name__ == "__main__":
    main()
