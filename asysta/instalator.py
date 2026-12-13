r"""shhh - instalator (okienko): pluginy do MX Bikes, program, skroty, wiedza z GitHuba, przypisanie gazu i hamulca.

Budowanie (PyInstaller, w srodku shhh.exe i pluginy):
  python -m PyInstaller --onefile --windowed --name shhh_instalator --add-data <shhh.exe>;. --add-data <plugin>;plugin ... instalator.py
"""
import os, shutil, subprocess, sys, threading, time, tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox

sys.path.insert(0, str(Path(__file__).resolve().parent))
import asysta as A

BUNDLE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
PROG = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "shhh"
DESKTOP = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
STARTMENU = Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
BG, FG, MUTED, ACC, ERR = "#15171c", "#e6e6e6", "#9aa0aa", "#5fd38d", "#e07a6b"

def skrot(lnk, target):
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
          f"$s.TargetPath='{target}';$s.WorkingDirectory='{Path(target).parent}';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=0x08000000, check=False)

class App:
    def __init__(self, root):
        self.root = root
        root.title("shhh - instalator"); root.configure(bg=BG); root.resizable(False, False)
        f = lambda size=10, w="normal": ("Segoe UI", size, w)
        tk.Label(root, text="shhh", font=f(26, "bold"), bg=BG, fg=FG).pack(anchor="w", padx=24, pady=(18, 0))
        tk.Label(root, text="Asystent wheelie do MX Bikes: nakładka w grze i AI, które trzyma gaz i tylny hamulec.",
                 font=f(10), bg=BG, fg=MUTED).pack(anchor="w", padx=24)

        box = tk.Frame(root, bg=BG); box.pack(fill="x", padx=24, pady=(16, 4))
        tk.Label(box, text="1. Folder pluginów MX Bikes", font=f(11, "bold"), bg=BG, fg=FG).grid(row=0, column=0, sticky="w", columnspan=2)
        pl = A.znajdz_gre()
        self.game = tk.StringVar(value=str(pl) if pl else "")
        tk.Entry(box, textvariable=self.game, width=62, bg="#22262e", fg=FG, insertbackground=FG, relief="flat").grid(row=1, column=0, sticky="we", pady=4)
        tk.Button(box, text="Zmień...", command=self.wybierz, bg="#2b303a", fg=FG, relief="flat", padx=10).grid(row=1, column=1, padx=(8, 0))
        if not pl:
            tk.Label(box, text="Nie znalazłem gry automatycznie - wskaż folder MX Bikes\\plugins.", font=f(9), bg=BG, fg=ERR).grid(row=2, column=0, sticky="w")

        self.desk = tk.BooleanVar(value=True); self.know = tk.BooleanVar(value=True)
        opt = tk.Frame(root, bg=BG); opt.pack(fill="x", padx=24)
        for txt, var in (("Skrót na pulpicie", self.desk), ("Pobierz wiedzę z GitHuba", self.know)):
            tk.Checkbutton(opt, text=txt, variable=var, bg=BG, fg=FG, selectcolor="#22262e", activebackground=BG,
                           activeforeground=FG, font=f(10)).pack(anchor="w")
        self.btn = tk.Button(root, text="Instaluj", command=self.instaluj, bg=ACC, fg="#0d1a12", relief="flat",
                             font=f(11, "bold"), padx=18, pady=6)
        self.btn.pack(anchor="w", padx=24, pady=(10, 6))
        tk.Label(root, text="Zamknij grę przed instalacją (gra wczytuje pluginy tylko przy starcie).", font=f(9), bg=BG, fg=MUTED).pack(anchor="w", padx=24)

        tk.Label(root, text="2. Przypisanie w grze", font=f(11, "bold"), bg=BG, fg=FG).pack(anchor="w", padx=24, pady=(16, 0))
        tk.Label(root, text="Uruchom grę, wejdź w Options > Controls, kliknij przycisk poniżej, a potem w ciągu 15 s\n"
                            "akcję w grze (Throttle albo Rear brake). Kierownica, jeździec i biegi zostają na Twoim padzie.",
                 font=f(9), bg=BG, fg=MUTED, justify="left").pack(anchor="w", padx=24)
        bb = tk.Frame(root, bg=BG); bb.pack(anchor="w", padx=24, pady=6)
        self.bind_btns = []
        for txt, axis in (("Gaz (15 s)", "gaz"), ("Hamulec tył (15 s)", "tyl")):
            b = tk.Button(bb, text=txt, command=lambda a=axis: self.bind(a), bg="#2b303a", fg=FG, relief="flat", padx=12, pady=4)
            b.pack(side="left", padx=(0, 8)); self.bind_btns.append(b)

        self.status = tk.Label(root, text="", font=("Consolas", 9), bg="#101216", fg=FG, justify="left", anchor="nw",
                               width=86, height=9, padx=8, pady=6)
        self.status.pack(padx=24, pady=(12, 8))
        foot = tk.Frame(root, bg=BG); foot.pack(fill="x", padx=24, pady=(0, 16))
        tk.Button(foot, text="Odinstaluj", command=self.odinstaluj, bg=BG, fg=MUTED, relief="flat").pack(side="left")
        tk.Button(foot, text="Uruchom shhh", command=self.uruchom, bg="#2b303a", fg=FG, relief="flat", padx=12).pack(side="right")
        self.lines = []

    def log(self, s, color=None):
        self.lines = (self.lines + [s])[-9:]
        self.root.after(0, lambda: self.status.config(text="\n".join(self.lines), fg=color or FG))

    def wybierz(self):
        d = filedialog.askdirectory(title="Folder MX Bikes\\plugins")
        if d: self.game.set(d)

    def instaluj(self):
        self.btn.config(state="disabled"); threading.Thread(target=self._instaluj, daemon=True).start()

    def _instaluj(self):
        try:
            pl = Path(self.game.get())
            if not (pl.parent / "mxbikes.exe").exists():
                self.log("To nie jest folder MX Bikes\\plugins (brak mxbikes.exe obok).", ERR); return
            self.log(f"Pluginy -> {pl}")
            (pl / "shhh_data").mkdir(parents=True, exist_ok=True)
            for f in A.PLUGINY:
                try: shutil.copy(BUNDLE / "plugin" / f, pl / f); self.log(f"  {f}")
                except PermissionError:
                    self.log(f"  {f}: plik zajęty - zamknij grę i kliknij Instaluj jeszcze raz", ERR); return
            if not (pl / "shhh.ini").exists(): shutil.copy(BUNDLE / "plugin" / "shhh.ini", pl / "shhh.ini")
            PROG.mkdir(parents=True, exist_ok=True)
            try: shutil.copy(BUNDLE / "shhh.exe", PROG / "shhh.exe"); self.log(f"Program -> {PROG}")
            except PermissionError: self.log("shhh.exe jest uruchomiony - zamknij go i kliknij Instaluj jeszcze raz", ERR); return
            STARTMENU.mkdir(parents=True, exist_ok=True)
            skrot(str(STARTMENU / "shhh.lnk"), str(PROG / "shhh.exe"))
            if self.desk.get(): skrot(str(DESKTOP / "shhh.lnk"), str(PROG / "shhh.exe")); self.log("Skrót na pulpicie i w menu Start")
            if self.know.get():
                self.log("Pobieram wiedzę z GitHuba...")
                try: self.log("  " + A.update_wiedzy(A.DOMYSLNE["github"], A.DOMYSLNE["galaz"], log=lambda s: None))
                except Exception as e: self.log(f"  nie udało się ({type(e).__name__}) - exe spróbuje przy starcie", ERR)
            self.log("Gotowe. Uruchom grę i zrób krok 2 (przypisanie gazu i hamulca).", ACC)
        finally:
            self.root.after(0, lambda: self.btn.config(state="normal"))

    def bind(self, axis):
        for b in self.bind_btns: b.config(state="disabled")
        def run():
            p = A.Pad(); t0 = time.perf_counter(); last = -1
            while (el := time.perf_counter() - t0) < 15.0:
                left = int(15 - el)
                if left != last: self.log(f"Ruszam osią '{'gaz' if axis == 'gaz' else 'hamulec tył'}' Claude Pad... kliknij akcję w Controls ({left} s)"); last = left
                p.neutral(); p.set(**{axis: 0.5 - 0.5 * A.math.cos(el * A.math.pi)}); p.send(); time.sleep(0.01)
            p.neutral(); p.send(); self.log("Koniec. Sprawdź w Controls, czy przy akcji jest Claude Pad.", ACC)
            self.root.after(0, lambda: [b.config(state="normal") for b in self.bind_btns])
        threading.Thread(target=run, daemon=True).start()

    def uruchom(self):
        exe = PROG / "shhh.exe"
        if exe.exists(): subprocess.Popen([str(exe)], cwd=str(PROG), creationflags=0x00000010)
        else: self.log("Najpierw zainstaluj.", ERR)

    def odinstaluj(self):
        if not messagebox.askyesno("shhh", "Usunąć pluginy shhh z gry, program i skróty? Wiedza w %APPDATA%\\shhh zostaje."): return
        pl = Path(self.game.get())
        for f in ["shhh.dlo", "shhh.ini", "claude_telemetry.dlo", "claude_pad.dli"]:
            try: (pl / f).unlink(missing_ok=True)
            except PermissionError: self.log(f"{f}: zajęty - zamknij grę", ERR)
        shutil.rmtree(pl / "shhh_data", ignore_errors=True)
        for p in (DESKTOP / "shhh.lnk", STARTMENU / "shhh.lnk"): p.unlink(missing_ok=True)
        shutil.rmtree(PROG, ignore_errors=True)
        self.log("Odinstalowano.", ACC)

if __name__ == "__main__":
    root = tk.Tk(); App(root); root.mainloop()
