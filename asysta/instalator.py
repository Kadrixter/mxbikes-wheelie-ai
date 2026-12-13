r"""shhh - maly instalator (okienko): pobiera z GitHuba pluginy i shhh.exe, robi skroty, pobiera wiedze,
pomaga przypisac gaz i hamulec. Bez pygame i bez spakowanych plikow, zeby exe byl maly.

Budowanie:
  python -m PyInstaller --onefile --windowed --name shhh_instalator instalator.py
"""
import os, re, shutil, subprocess, sys, threading, time, tkinter as tk, urllib.request, winreg
from pathlib import Path
from tkinter import filedialog, messagebox

REPO = "Kadrixter/mxbikes-wheelie-ai"
RAW = f"https://raw.githubusercontent.com/{REPO}/main/plugin/"
EXE_URL = f"https://github.com/{REPO}/releases/latest/download/shhh.exe"
PLUGINY = ["shhh.dlo", "claude_telemetry.dlo", "claude_pad.dli", "shhh_data/RobotoMono-Regular.fnt"]
PROG = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "Programs" / "shhh"
EXE = PROG / "shhh.exe"
DESKTOP = Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Desktop"
STARTMENU = Path(os.environ.get("APPDATA", str(Path.home()))) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
NOWIN = 0x08000000
BG, FG, MUTED, ACC, ERR = "#15171c", "#e6e6e6", "#9aa0aa", "#5fd38d", "#e07a6b"

def znajdz_gre():
    """Folder plugins MX Bikes ze Steama (rejestr + libraryfolders.vdf)."""
    steam = []
    for root, key in ((winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam"), (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam")):
        try:
            with winreg.OpenKey(root, key) as k:
                for name in ("SteamPath", "InstallPath"):
                    try: steam.append(Path(winreg.QueryValueEx(k, name)[0]))
                    except OSError: pass
        except OSError: pass
    steam.append(Path(r"C:\Program Files (x86)\Steam"))
    libs = []
    for s in steam:
        libs.append(s)
        vdf = s / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            libs += [Path(p.replace("\\\\", "\\")) for p in re.findall(r'"path"\s+"([^"]+)"', vdf.read_text(errors="ignore"))]
    for lib in libs:
        pl = lib / "steamapps" / "common" / "MX Bikes" / "plugins"
        if (pl.parent / "mxbikes.exe").exists(): return pl
    return None

PAD_GUID = "c1a0de00-6d78-4b00-8000-436c61756465"          # Claude Pad (claude_pad.dli), taki sam na kazdym komputerze
LINIE = {"CTRL_THROTTLE": f"CTRL_THROTTLE C_AXIS {PAD_GUID} 1 0 0.000000 0.000000 0.000000 0 0.000000 0.000000 0 0.000000 0.000000 0.000000",
         "CTRL_REARBRAKE": f"CTRL_REARBRAKE C_AXIS {PAD_GUID} 3 0 0.000000 0.000000 0.000000 0 0.000000 0.000000 0 0.000000 0.000000 0.000000"}

def profile():
    """Pliki controls.txt wszystkich profili MX Bikes (Dokumenty moga byc przeniesione, np. na OneDrive)."""
    docs = Path.home() / "Documents"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            docs = Path(os.path.expandvars(winreg.QueryValueEx(k, "Personal")[0]))
    except OSError: pass
    return sorted((docs / "PiBoSo" / "MX Bikes" / "profiles").glob("*/controls.txt"))

def gra_dziala():
    r = subprocess.run(["tasklist", "/FI", "IMAGENAME eq mxbikes.exe", "/NH"], capture_output=True, text=True, creationflags=NOWIN)
    return "mxbikes.exe" in (r.stdout or "").lower()

def przypisz_w_profilu(ctrl):
    """Gaz i hamulec tylny -> osie Claude Pad. Kopia controls.txt.przed_shhh przy pierwszej zmianie. Zwraca opis."""
    raw = ctrl.read_bytes().decode("latin-1")
    lines = raw.replace("\r\n", "\n").split("\n")
    if lines and lines[-1] == "": lines.pop()
    stare = {l.split(" ", 1)[0]: l for l in lines if l.strip()}
    if all(stare.get(k) == v for k, v in LINIE.items()): return "już przypisane"
    bak = ctrl.with_name("controls.txt.przed_shhh")
    if not bak.exists(): shutil.copy(ctrl, bak)
    out, done = [], set()
    for l in lines:
        k = l.split(" ", 1)[0]
        if k in LINIE: out.append(LINIE[k]); done.add(k)
        else: out.append(l)
    out += [v for k, v in LINIE.items() if k not in done]
    ctrl.write_bytes(("\r\n".join(out) + "\r\n").encode("latin-1"))
    return "przypisano"

def pobierz(url, cel, postep=None):
    """Pobiera do pliku .part i podmienia dopiero na koncu (stary plik zostaje, gdy cos pojdzie nie tak)."""
    cel.parent.mkdir(parents=True, exist_ok=True)
    tmp = cel.with_name(cel.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": "shhh-instalator"})
    with urllib.request.urlopen(req, timeout=30) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0); done = 0
        while chunk := r.read(1 << 16):
            f.write(chunk); done += len(chunk)
            if postep and total: postep(done, total)
    os.replace(tmp, cel)

def skrot(lnk, target):
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut('{lnk}');"
          f"$s.TargetPath='{target}';$s.WorkingDirectory='{Path(target).parent}';$s.Save()")
    subprocess.run(["powershell", "-NoProfile", "-Command", ps], creationflags=NOWIN, check=False)

class App:
    def __init__(self, root):
        self.root = root
        root.title("shhh - instalator"); root.configure(bg=BG); root.resizable(False, False)
        f = lambda size=10, w="normal": ("Segoe UI", size, w)
        tk.Label(root, text="shhh", font=f(26, "bold"), bg=BG, fg=FG).pack(anchor="w", padx=24, pady=(18, 0))
        tk.Label(root, text="Asystent wheelie do MX Bikes: nakładka w grze i AI, które trzyma gaz i tylny hamulec.\n"
                            "Instalator pobiera aktualne pliki z GitHuba.", font=f(10), bg=BG, fg=MUTED, justify="left").pack(anchor="w", padx=24)

        box = tk.Frame(root, bg=BG); box.pack(fill="x", padx=24, pady=(16, 4))
        tk.Label(box, text="1. Folder pluginów MX Bikes", font=f(11, "bold"), bg=BG, fg=FG).grid(row=0, column=0, sticky="w", columnspan=2)
        pl = znajdz_gre()
        self.game = tk.StringVar(value=str(pl) if pl else "")
        tk.Entry(box, textvariable=self.game, width=62, bg="#22262e", fg=FG, insertbackground=FG, relief="flat").grid(row=1, column=0, sticky="we", pady=4)
        tk.Button(box, text="Zmień...", command=self.wybierz, bg="#2b303a", fg=FG, relief="flat", padx=10).grid(row=1, column=1, padx=(8, 0))
        if not pl:
            tk.Label(box, text="Nie znalazłem gry automatycznie - wskaż folder MX Bikes\\plugins.", font=f(9), bg=BG, fg=ERR).grid(row=2, column=0, sticky="w")

        self.desk = tk.BooleanVar(value=True)
        tk.Checkbutton(root, text="Skrót na pulpicie", variable=self.desk, bg=BG, fg=FG, selectcolor="#22262e",
                       activebackground=BG, activeforeground=FG, font=f(10)).pack(anchor="w", padx=24)
        self.btn = tk.Button(root, text="Instaluj", command=self.instaluj, bg=ACC, fg="#0d1a12", relief="flat",
                             font=f(11, "bold"), padx=18, pady=6)
        self.btn.pack(anchor="w", padx=24, pady=(10, 6))
        tk.Label(root, text="Zamknij grę przed instalacją (gra wczytuje pluginy tylko przy starcie).", font=f(9), bg=BG, fg=MUTED).pack(anchor="w", padx=24)

        tk.Label(root, text="2. Gaz i hamulec tylny dla AI", font=f(11, "bold"), bg=BG, fg=FG).pack(anchor="w", padx=24, pady=(16, 0))
        tk.Label(root, text="Instaluj sam przypisuje w grze Throttle i Rear brake do Claude Pad (we wszystkich profilach).\n"
                            "Twój gaz i hamulec z pada przechodzą przez shhh, więc shhh musi być włączony podczas jazdy.\n"
                            "Ręcznie (gdy gra jest włączona): Options > Controls, przycisk poniżej, w ciągu 15 s kliknij akcję w grze.",
                 font=f(9), bg=BG, fg=MUTED, justify="left").pack(anchor="w", padx=24)
        bb = tk.Frame(root, bg=BG); bb.pack(anchor="w", padx=24, pady=6)
        self.bind_btns = []
        b = tk.Button(bb, text="Przypisz automatycznie", command=self.przypisz, bg="#2b303a", fg=FG, relief="flat", padx=12, pady=4)
        b.pack(side="left", padx=(0, 8))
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

    def log(self, s, color=None, nadpisz=False):
        if nadpisz and self.lines: self.lines[-1] = s
        else: self.lines = (self.lines + [s])[-9:]
        txt = "\n".join(self.lines)
        self.root.after(0, lambda: self.status.config(text=txt, fg=color or FG))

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
            for f in PLUGINY + ([] if (pl / "shhh.ini").exists() else ["shhh.ini"]):
                try: pobierz(RAW + f, pl / f); self.log(f"  {f}")
                except PermissionError:
                    self.log(f"  {f}: plik zajęty - zamknij grę i kliknij Instaluj jeszcze raz", ERR); return
            self.log("Pobieram program shhh.exe...")
            try:
                pobierz(EXE_URL, EXE, lambda d, t: self.log(f"Pobieram program shhh.exe... {d * 100 // t}% ({t >> 20} MB)", nadpisz=True))
            except PermissionError:
                self.log("shhh.exe jest uruchomiony - zamknij go i kliknij Instaluj jeszcze raz", ERR); return
            STARTMENU.mkdir(parents=True, exist_ok=True)
            skrot(str(STARTMENU / "shhh.lnk"), str(EXE))
            if self.desk.get(): skrot(str(DESKTOP / "shhh.lnk"), str(EXE))
            self.log("Skróty: menu Start" + (" i pulpit" if self.desk.get() else ""))
            self._przypisz()
            self.log("Pobieram wiedzę z GitHuba...")
            r = subprocess.run([str(EXE), "--update"], cwd=str(PROG), capture_output=True, text=True, creationflags=NOWIN)
            last = [l for l in (r.stdout or "").splitlines() if l.startswith("update:")]
            self.log("  " + (last[-1] if last else "nie udało się - program spróbuje przy starcie"), None if last else ERR)
            self.log("Gotowe. Uruchom skrót shhh, potem grę.", ACC)
        except Exception as e:
            self.log(f"Błąd: {type(e).__name__}: {e}", ERR)
        finally:
            self.root.after(0, lambda: self.btn.config(state="normal"))

    def przypisz(self):
        threading.Thread(target=self._przypisz, daemon=True).start()

    def _przypisz(self):
        if gra_dziala():
            self.log("Gaz/hamulec: zamknij grę (zapisuje sterowanie przy wyjściu) albo przypisz ręcznie.", ERR); return
        prof = profile()
        if not prof:
            self.log("Gaz/hamulec: brak profilu z controls.txt - uruchom raz grę albo przypisz ręcznie.", ERR); return
        for c in prof:
            try: self.log(f"Gaz/hamulec -> Claude Pad, profil {c.parent.name}: {przypisz_w_profilu(c)}")
            except OSError as e: self.log(f"profil {c.parent.name}: {e}", ERR)

    def bind(self, axis):
        if not EXE.exists(): self.log("Najpierw zainstaluj.", ERR); return
        for b in self.bind_btns: b.config(state="disabled")
        def run():
            p = subprocess.Popen([str(EXE), "--bind", axis], cwd=str(PROG), creationflags=NOWIN,
                                 stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            t0 = time.time(); self.log("")
            while p.poll() is None:
                left = max(0, int(17 - (time.time() - t0)))
                self.log(f"Ruszam osią '{'gaz' if axis == 'gaz' else 'hamulec tył'}' Claude Pad - kliknij akcję w Controls (ok. {left} s)", nadpisz=True)
                time.sleep(0.25)
            self.log("Koniec. Sprawdź w Controls, czy przy akcji jest Claude Pad.", ACC)
            self.root.after(0, lambda: [b.config(state="normal") for b in self.bind_btns])
        threading.Thread(target=run, daemon=True).start()

    def uruchom(self):
        if EXE.exists(): subprocess.Popen([str(EXE)], cwd=str(PROG), creationflags=0x00000010)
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
