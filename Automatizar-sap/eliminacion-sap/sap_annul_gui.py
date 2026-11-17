"""Tkinter launcher for sap_annul_batch.py.

Pick a WA/WE workbook, press Ejecutar and watch the run: the selected file, its
type, code count and date range, the SAP login wait and every runner line.

The annulment logic stays in sap_annul_batch.py; this only starts it as a child
process and shows its output.
"""
import os
import queue
import re
import subprocess
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext

from sap_annul_batch import load_inventory, state_paths

HERE = os.path.dirname(os.path.abspath(__file__))
RUNNER = os.path.join(HERE, "sap_annul_batch.py")
DEFAULT_SESSION = "sap-pda"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class App:
    def __init__(self, root):
        self.root = root
        self.proc = None
        self.output = queue.Queue()
        self.workbook = ""
        self.total = 0
        self.annulled = 0
        self.alerts = 0
        self.cancelled = False
        root.title("Eliminación PDA — SAP")
        root.geometry("980x620")

        frame = tk.Frame(root, padx=12, pady=10)
        frame.pack(fill="both", expand=True)
        frame.columnconfigure(1, weight=1)

        tk.Label(frame, text="Archivo:").grid(row=0, column=0, sticky="w")
        self.path_field = tk.Entry(frame, state="readonly")
        self.path_field.grid(row=0, column=1, sticky="ew", padx=6)
        tk.Button(frame, text="Seleccionar…", command=self.pick).grid(row=0, column=2)

        self.info = tk.Label(frame, text="Ningún archivo seleccionado.", anchor="w",
                             font=("Segoe UI", 10, "bold"))
        self.info.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(6, 10))

        tk.Label(frame, text="Sesión:").grid(row=2, column=0, sticky="w")
        self.session = tk.Entry(frame, width=28)
        self.session.insert(0, DEFAULT_SESSION)
        self.session.grid(row=2, column=1, sticky="w", padx=6)

        self.dry_run = tk.BooleanVar(value=True)
        tk.Checkbutton(frame, text="Solo verificar (--dry-run, no anula)",
                       variable=self.dry_run).grid(row=2, column=2, sticky="e")

        self.status = tk.Label(frame, text="Elegí un archivo WA o WE.", anchor="w",
                               font=("Segoe UI", 11, "bold"), fg="#444444")
        self.status.grid(row=3, column=0, columnspan=3, sticky="ew", pady=10)

        actions = tk.Frame(frame)
        actions.grid(row=4, column=0, columnspan=3, sticky="ew", pady=(0, 8))
        tk.Button(actions, text="Abrir log", command=self.open_log).pack(side="left")
        self.run_button = tk.Button(actions, text="Ejecutar", width=14, command=self.start)
        self.run_button.pack(side="right")
        self.cancel_button = tk.Button(actions, text="Cancelar", width=12, state="disabled",
                                       command=self.cancel)
        self.cancel_button.pack(side="right", padx=6)

        self.log = scrolledtext.ScrolledText(frame, height=24, state="disabled",
                                             font=("Consolas", 9), wrap="word")
        self.log.grid(row=5, column=0, columnspan=3, sticky="nsew")
        frame.rowconfigure(5, weight=1)

        root.report_callback_exception = self.on_error
        root.protocol("WM_DELETE_WINDOW", self.close)

    def pick(self):
        chosen = filedialog.askopenfilename(
            title="Workbook WA o WE", initialdir=HERE,
            filetypes=[("Excel", "*.xlsx"), ("Todos", "*.*")])
        if chosen:
            self.select(chosen)

    def select(self, path):
        self.path_field.configure(state="normal")
        self.path_field.delete(0, "end")
        self.path_field.insert(0, path)
        self.path_field.configure(state="readonly")
        try:
            kind, codes, start, end = load_inventory(path)
        except Exception as error:
            self.workbook = ""
            self.info.configure(text="Archivo no válido: %s" % error, fg="#a40000")
            self.status.configure(text="No se puede ejecutar este archivo.", fg="#a40000")
            return
        self.workbook = path
        self.total = len(codes)
        self.annulled = 0
        self.info.configure(text="%s · %s operaciones · %s .. %s"
                                % (kind, len(codes), start, end), fg="#006400")
        self.status.configure(text="Listo para ejecutar.", fg="#444444")

    def start(self):
        if self.proc is not None:
            return
        if not self.workbook:
            messagebox.showwarning("Sin archivo", "Elegí primero un workbook WA o WE.")
            return
        session = self.session.get().strip()
        if not session:
            messagebox.showwarning("Sin sesión", "Escribí el nombre de la sesión de agent-browser.")
            return
        command = [sys.executable, RUNNER, self.workbook, "--session", session]
        if self.dry_run.get():
            command.append("--dry-run")
        self.log.configure(state="normal")
        self.log.delete("1.0", "end")
        self.log.configure(state="disabled")
        self.status.configure(text="Iniciando…", fg="#444444")
        self.run_button.configure(state="disabled")
        self.annulled = 0
        self.alerts = 0
        self.cancelled = False
        env = dict(os.environ, PYTHONIOENCODING="utf-8")
        try:
            self.proc = subprocess.Popen(command, stdout=subprocess.PIPE,
                                         stderr=subprocess.STDOUT, text=True,
                                         encoding="utf-8", errors="replace",
                                         creationflags=NO_WINDOW, env=env)
        except OSError as error:
            self.status.configure(text="No se pudo iniciar el runner: %s" % error, fg="#a40000")
            self.append("ERROR: no se pudo iniciar %s: %s" % (RUNNER, error))
            self.run_button.configure(state="normal")
            messagebox.showerror("No se pudo iniciar", "No se pudo lanzar el runner:\n%s" % error)
            return
        self.cancel_button.configure(state="normal")
        threading.Thread(target=self.read_output, args=(self.proc,), daemon=True).start()
        self.root.after(100, self.drain)

    def read_output(self, proc):
        try:
            for line in proc.stdout:
                self.output.put(line.rstrip())
        finally:
            self.output.put(None)  # the UI must never wait forever for the child

    def cancel(self):
        if self.proc is None:
            return
        if not messagebox.askyesno("Cancelar corrida",
                                   "¿Cortar la corrida? Lo ya anulado queda guardado."):
            return
        self.cancelled = True
        self.proc.terminate()

    def open_log(self):
        if not self.workbook:
            messagebox.showwarning("Sin archivo", "Elegí primero un workbook WA o WE.")
            return
        _, log_path = state_paths(self.workbook)
        if os.path.exists(log_path):
            os.startfile(log_path)
        else:
            messagebox.showinfo("Sin log todavía",
                                "Este archivo todavía no generó log:\n%s" % log_path)

    def on_error(self, exc_type, exc_value, exc_tb):
        messagebox.showerror("Error inesperado", "%s: %s" % (exc_type.__name__, exc_value))
        self.append("ERROR: %s: %s" % (exc_type.__name__, exc_value))

    def drain(self):
        finished = False
        while True:
            try:
                line = self.output.get_nowait()
            except queue.Empty:
                break
            if line is None:
                finished = True
                continue
            self.append(line)
            self.describe(line)
        if finished:
            code = self.proc.wait()
            self.proc = None
            self.run_button.configure(state="normal")
            self.cancel_button.configure(state="disabled")
            if self.cancelled:
                self.status.configure(text="Cancelado; lo ya anulado quedó guardado.", fg="#b36b00")
            elif code == 0 and self.alerts:
                self.status.configure(text="Terminó bien con %s alerta(s); revisá el log." % self.alerts,
                                      fg="#b36b00")
            elif code == 0:
                self.status.configure(text="Terminó bien.", fg="#006400")
            else:
                self.status.configure(text="Terminó con error (código %s); revisá el log." % code,
                                      fg="#a40000")
            self.root.bell()
        if self.proc is not None:
            self.root.after(100, self.drain)

    def append(self, line):
        self.log.configure(state="normal")
        self.log.insert("end", line + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def describe(self, line):
        body = line.split("] ", 1)[-1]
        if "SAP login required" in body:
            self.status.configure(text="Esperando login en SAP: iniciá sesión en la ventana abierta.",
                                  fg="#b36b00")
            self.root.bell()
        elif "login detected" in body:
            self.status.configure(text="Login OK; preparando el cockpit…", fg="#b36b00")
        elif body.startswith("prepare: "):
            self.status.configure(text="Preparando: " + body[len("prepare: "):], fg="#444444")
        elif body.startswith("ALERT"):
            self.alerts += 1
            self.status.configure(text="Alerta: el reporte no muestra todos los códigos; "
                                       "se omiten los faltantes (ver log).", fg="#b36b00")
        elif body.startswith("preflight inventory"):
            self.status.configure(text="Preflight completo; anulando…", fg="#b36b00")
        elif body.startswith("starting: "):
            match = re.search(r"green=(\d+)", body)
            if match:
                self.total = int(match.group(1))
            self.status.configure(text="Anulando 0/%s…" % self.total, fg="#b36b00")
        elif body.startswith("OK "):
            self.annulled += 1
            code = body.split()[1].rstrip(":")
            self.status.configure(text="Anulando %s/%s (%s)" % (self.annulled, self.total, code),
                                  fg="#b36b00")
        elif body.startswith("DRY-RUN"):
            self.status.configure(text="Dry-run terminado; no se anuló nada.", fg="#006400")
        elif body.startswith("FINAL"):
            self.status.configure(text="Anulación terminada.", fg="#006400")

    def close(self):
        if self.proc is not None:
            if not messagebox.askyesno("Corrida en curso",
                                       "Hay una corrida en curso y se va a cortar. ¿Cerrar igual?"):
                return
            self.proc.terminate()
        self.root.destroy()


def main():
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()
