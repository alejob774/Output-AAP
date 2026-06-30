
"""
app_ui.py
=========
Interfaz gráfica (Tkinter) para procesar archivos AAP -> OUTPUT.

Doble clic en el archivo (o `python app_ui.py`) para abrir la ventana.
"""

from __future__ import annotations

import logging
import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from aap_filler import process_files


# ---------------------------------------------------------------------------
# Handler de logging que redirige al widget de la UI vía Queue (thread-safe)
# ---------------------------------------------------------------------------

class QueueLogHandler(logging.Handler):
    def __init__(self, log_queue: "queue.Queue[str]") -> None:
        super().__init__()
        self.log_queue = log_queue

    def emit(self, record: logging.LogRecord) -> None:
        self.log_queue.put(self.format(record))


# ---------------------------------------------------------------------------
# Aplicación principal
# ---------------------------------------------------------------------------

class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("AAP → OUTPUT Filler — GM Pricing")
        self.geometry("820x600")
        self.minsize(700, 480)

        # Variables enlazadas a los Entry
        self.output_path = tk.StringVar()
        self.aap_path = tk.StringVar()
        self.out_path = tk.StringVar()

        # Cola para logs entre hilos
        self.log_queue: "queue.Queue[str]" = queue.Queue()

        self._build_ui()
        self._setup_logger()
        self.after(100, self._poll_log_queue)

    # ----- Construcción de la UI -----

    def _build_ui(self) -> None:
        # Frame de selección de archivos
        files_frame = ttk.LabelFrame(self, text="Archivos")
        files_frame.pack(fill="x", padx=10, pady=(10, 6))

        self._row_picker(
            files_frame, row=0,
            label="Archivo OUTPUT (.xlsx):",
            var=self.output_path,
            command=self._pick_output,
        )
        self._row_picker(
            files_frame, row=1,
            label="Archivo AAP (.xlsx):",
            var=self.aap_path,
            command=self._pick_aap,
        )
        self._row_picker(
            files_frame, row=2,
            label="Guardar resultado como:",
            var=self.out_path,
            command=self._pick_save,
            btn_text="Elegir…",
        )
        files_frame.columnconfigure(1, weight=1)

        # Barra de acción
        action_frame = ttk.Frame(self)
        action_frame.pack(fill="x", padx=10, pady=4)

        self.process_btn = ttk.Button(
            action_frame, text="▶  Procesar", command=self._run
        )
        self.process_btn.pack(side="left")

        ttk.Button(action_frame, text="Limpiar logs",
                   command=self._clear_log).pack(side="left", padx=6)

        self.status_lbl = ttk.Label(action_frame, text="Listo.", foreground="#666")
        self.status_lbl.pack(side="right")

        # Progress bar (indeterminada mientras se procesa)
        self.progress = ttk.Progressbar(self, mode="indeterminate")
        self.progress.pack(fill="x", padx=10, pady=(0, 6))

        # Área de logs
        log_frame = ttk.LabelFrame(self, text="Logs")
        log_frame.pack(fill="both", expand=True, padx=10, pady=(0, 10))

        self.log_widget = tk.Text(
            log_frame, wrap="none", state="disabled",
            bg="#111", fg="#eee",
            insertbackground="#eee",
            font=("Consolas", 10),
        )
        self.log_widget.pack(fill="both", expand=True, side="left")

        scroll = ttk.Scrollbar(log_frame, command=self.log_widget.yview)
        scroll.pack(side="right", fill="y")
        self.log_widget.config(yscrollcommand=scroll.set)

    def _row_picker(self, parent, row: int, label: str, var: tk.StringVar,
                    command, btn_text: str = "Buscar…") -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w",
                                            padx=8, pady=6)
        ttk.Entry(parent, textvariable=var).grid(
            row=row, column=1, sticky="ew", padx=8, pady=6
        )
        ttk.Button(parent, text=btn_text, command=command).grid(
            row=row, column=2, sticky="e", padx=8, pady=6
        )

    # ----- Selectores de archivo -----

    def _pick_output(self) -> None:
        path = filedialog.askopenfilename(
            title="Selecciona el archivo OUTPUT",
            filetypes=[("Excel", "*.xlsx *.xlsm")],
        )
        if path:
            self.output_path.set(path)
            # Sugerir nombre de salida si está vacío
            if not self.out_path.get():
                p = Path(path)
                self.out_path.set(str(p.with_name(p.stem + "_FILLED.xlsx")))

    def _pick_aap(self) -> None:
        path = filedialog.askopenfilename(
            title="Selecciona el archivo AAP",
            filetypes=[("Excel", "*.xlsx *.xlsm")],
        )
        if path:
            self.aap_path.set(path)

    def _pick_save(self) -> None:
        path = filedialog.asksaveasfilename(
            title="Guardar resultado como…",
            defaultextension=".xlsx",
            filetypes=[("Excel", "*.xlsx")],
        )
        if path:
            self.out_path.set(path)

    # ----- Logging puente UI/worker -----

    def _setup_logger(self) -> None:
        self.logger = logging.getLogger("aap_filler")
        self.logger.setLevel(logging.INFO)
        # Evitar handlers duplicados si la UI se reabre en el mismo proceso
        self.logger.handlers = []
        handler = QueueLogHandler(self.log_queue)
        handler.setFormatter(logging.Formatter("[%(levelname)s] %(message)s"))
        self.logger.addHandler(handler)

    def _poll_log_queue(self) -> None:
        """Lee del queue y vuelca al widget cada 100ms en el hilo de la UI."""
        while True:
            try:
                msg = self.log_queue.get_nowait()
            except queue.Empty:
                break
            self._append_log(msg)
        self.after(100, self._poll_log_queue)

    def _append_log(self, msg: str) -> None:
        self.log_widget.configure(state="normal")
        self.log_widget.insert("end", msg + "\n")
        self.log_widget.see("end")
        self.log_widget.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_widget.configure(state="normal")
        self.log_widget.delete("1.0", "end")
        self.log_widget.configure(state="disabled")

    # ----- Validación + ejecución en hilo aparte -----

    def _validate(self) -> bool:
        if not self.output_path.get() or not Path(self.output_path.get()).is_file():
            messagebox.showerror("Validación", "Selecciona un archivo OUTPUT válido.")
            return False
        if not self.aap_path.get() or not Path(self.aap_path.get()).is_file():
            messagebox.showerror("Validación", "Selecciona un archivo AAP válido.")
            return False
        if not self.out_path.get():
            messagebox.showerror("Validación", "Indica dónde guardar el resultado.")
            return False
        return True

    def _run(self) -> None:
        if not self._validate():
            return
        self.process_btn.config(state="disabled")
        self.status_lbl.config(text="Procesando…", foreground="#0a6")
        self.progress.start(10)
        # Worker en hilo aparte para no congelar la UI
        threading.Thread(target=self._worker, daemon=True).start()

    def _worker(self) -> None:
        try:
            _, unmatched = process_files(
                output_path=Path(self.output_path.get()),
                aap_path=Path(self.aap_path.get()),
                out_path=Path(self.out_path.get()),
                logger=self.logger,
            )
            # Volcar también el log de unmatched a un .txt al lado del Excel
            if unmatched:
                Path(self.out_path.get()).with_suffix(".unmatched.txt").write_text(
                    "\n".join(unmatched), encoding="utf-8"
                )
            self.after(0, lambda: self._on_done(unmatched))
        except Exception as exc:  # noqa: BLE001
            self.logger.exception("Error procesando: %s", exc)
            self.after(0, lambda: self._on_error(str(exc)))

    def _on_done(self, unmatched: list[str]) -> None:
        self.progress.stop()
        self.process_btn.config(state="normal")
        self.status_lbl.config(text="Terminado ✅", foreground="#0a6")
        msg = f"Archivo generado:\n{self.out_path.get()}"
        if unmatched:
            msg += (
                f"\n\nNameplates sin coincidencia: {len(unmatched)}"
                "\nRevisar hoja UNMATCHED y archivo .unmatched.txt."
            )
        messagebox.showinfo("Proceso completado", msg)

    def _on_error(self, err: str) -> None:
        self.progress.stop()
        self.process_btn.config(state="normal")
        self.status_lbl.config(text="Error", foreground="#a00")
        messagebox.showerror("Error", f"No se pudo procesar:\n\n{err}")


def main() -> None:
    App().mainloop()


if __name__ == "__main__":
    main()
