r"""Asystent wheelie: AI trzyma gaz i tylny hamulec, nakladka w grze (plugin shhh.dlo).

  python asysta.py                  asystent + nakladka w grze
  python asysta.py --okno           dodatkowo okienko Windows w lewym gornym rogu (gdy gra jest w oknie)
  python asysta.py --bind gaz|tyl   rusza osia Claude Pad przez 15 s (do przypisania w Controls)
  python asysta.py --update         tylko update wiedzy z GitHuba i koniec

Klawisze (dzialaja, gdy na wierzchu jest okno MX Bikes; przyciski pada zawsze):
  T    ustawienia: gaz, hamulec tyl, AI wl/wyl, pokaz/ukryj, update wiedzy z GitHuba
       (gora/dol albo krzyzak, Enter albo krzyzyk = wybierz, T/Esc/kolko = wyjdz)
  plus przypisane: AI wl/wyl i pokaz/ukryj (domyslnie R i Q). Zapis w asysta.json.
Wyglad nakladki (przezroczystosc, kolory, pozycja, rozmiar): plugins\shhh.ini w folderze gry.

Jak to dziala:
- W grze gaz i hamulec tylny sa przypisane do Claude Pad (os 1 i os 3), reszta do Twojego pada.
- AI wylaczone: przepisuje Twoj gaz i hamulec tylny (domyslnie R2 i L2) na Claude Pad, jedziesz normalnie.
- AI wlaczone: gaz i tylny hamulec z wiedzy bota dla tego motoru i biegu. Ty kierujesz i balansujesz.
  Wcisniety hamulec > 0,5 oddaje Ci sterowanie, gleba/pauza wylacza AI, przekret (kat > cel + 30) = ratunek.
"""
import argparse, ctypes, json, math, mmap, shutil, struct, sys, threading, time, urllib.request
from ctypes import wintypes
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
from mxb import Tele, Pad

FROZEN = getattr(sys, "frozen", False)                         # shhh.exe (PyInstaller): wiedza i ustawienia w %APPDATA%\shhh
HERE = (Path(__import__("os").environ.get("APPDATA", str(Path.home()))) / "shhh") if FROZEN else Path(__file__).resolve().parent
HERE.mkdir(parents=True, exist_ok=True)
BUNDLE = Path(getattr(sys, "_MEIPASS", HERE))                   # pliki pluginow spakowane w exe
MOTORY = HERE / "motory"
CONF = HERE / "asysta.json"
MOTORY.mkdir(exist_ok=True)
PITCH_SIGN = json.loads((MOTORY / "wspolne.json").read_text()).get("pitch_sign", -1) if (MOTORY / "wspolne.json").exists() else -1

RATUNEK = 30.0       # st ponad cel: zdejmij gaz, hamuj tylem
VK_ESC, VK_ENTER, VK_UP, VK_DOWN = 0x1B, 0x0D, 0x26, 0x28
DOMYSLNE = {"ai": "klaw:82", "widok": "klaw:81", "menu": "klaw:84",   # R, Q, T
            "gaz": "os:RT", "hamulec": "os:LT",                        # R2 / L2 (RT / LT na Xboxie)
            "github": "Kadrixter/mxbikes-wheelie-ai", "galaz": "main"}

u32 = ctypes.windll.user32
key_down = lambda vk: bool(u32.GetAsyncKeyState(vk) & 0x8000)
clamp = lambda x, lo=0.0, hi=1.0: lo if x < lo else hi if x > hi else x

def gra_na_wierzchu():
    h = u32.GetForegroundWindow(); buf = ctypes.create_unicode_buffer(128)
    u32.GetWindowTextW(h, buf, 128)
    return buf.value.startswith("MX Bikes")

def nazwa_klawisza(vk):
    sc = u32.MapVirtualKeyW(vk, 0)
    if vk in (0x21, 0x22, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2D, 0x2E): sc |= 0x100   # klawisze rozszerzone
    buf = ctypes.create_unicode_buffer(32)
    return buf.value if u32.GetKeyNameTextW(sc << 16, buf, 32) > 0 else f"VK {vk}"

NAZWY_OSI = {"RT": "R2/RT", "LT": "L2/LT", "LX+": "lewa galka prawo", "LX-": "lewa galka lewo", "LY+": "lewa galka dol",
             "LY-": "lewa galka gora", "RX+": "prawa galka prawo", "RX-": "prawa galka lewo", "RY+": "prawa galka dol", "RY-": "prawa galka gora"}
def opis(w):
    typ, kod = w.split(":", 1)
    if typ == "klaw": return nazwa_klawisza(int(kod))
    if typ == "os": return NAZWY_OSI.get(kod, kod)
    return f"pad {kod}"

# ---------------------------------------------------------------- pady: XInput (Xbox) albo SDL (DualSense i inne)
class XINPUT_GAMEPAD(ctypes.Structure):
    _fields_ = [("wButtons", wintypes.WORD), ("bLeftTrigger", ctypes.c_ubyte), ("bRightTrigger", ctypes.c_ubyte),
                ("sThumbLX", ctypes.c_short), ("sThumbLY", ctypes.c_short), ("sThumbRX", ctypes.c_short), ("sThumbRY", ctypes.c_short)]
class XINPUT_STATE(ctypes.Structure):
    _fields_ = [("dwPacketNumber", wintypes.DWORD), ("Gamepad", XINPUT_GAMEPAD)]
XI = None
for dll in ("xinput1_4", "xinput1_3", "xinput9_1_0"):
    try: XI = getattr(ctypes.windll, dll); break
    except OSError: pass
XBITS = {"dpad_gora": 0x1, "dpad_dol": 0x2, "dpad_lewo": 0x4, "dpad_prawo": 0x8, "start": 0x10, "back": 0x20,
         "L3": 0x40, "R3": 0x80, "LB": 0x100, "RB": 0x200, "A": 0x1000, "B": 0x2000, "X": 0x4000, "Y": 0x8000}

def polosie(prefix, v):
    """os -1..1 -> dwie polowki 0..1 ('LX+' i 'LX-')"""
    return {prefix + "+": max(0.0, v), prefix + "-": max(0.0, -v)}

class SdlPad:
    """DualSense i inne przez SDL (pygame-ce); bez HIDAPI, zeby nie zmieniac trybu pada w grze."""
    def __init__(self):
        import os
        os.environ.update(SDL_JOYSTICK_ALLOW_BACKGROUND_EVENTS="1", SDL_JOYSTICK_HIDAPI="0", PYGAME_HIDE_SUPPORT_PROMPT="1")
        import pygame; from pygame._sdl2 import controller
        self.pg, self.ctl = pygame, controller
        pygame.init(); controller.init(); pygame.joystick.init()
        self.c = None; self.name = ""; self.next_scan = 0.0
        # nazwy jak na DualSense (SDL: A = krzyzyk, B = kolko, X = kwadrat, Y = trojkat)
        self.btn = {"krzyzyk": pygame.CONTROLLER_BUTTON_A, "kolko": pygame.CONTROLLER_BUTTON_B, "kwadrat": pygame.CONTROLLER_BUTTON_X,
                    "trojkat": pygame.CONTROLLER_BUTTON_Y, "share": pygame.CONTROLLER_BUTTON_BACK, "options": pygame.CONTROLLER_BUTTON_START,
                    "L3": pygame.CONTROLLER_BUTTON_LEFTSTICK, "R3": pygame.CONTROLLER_BUTTON_RIGHTSTICK,
                    "L1": pygame.CONTROLLER_BUTTON_LEFTSHOULDER, "R1": pygame.CONTROLLER_BUTTON_RIGHTSHOULDER,
                    "dpad_gora": pygame.CONTROLLER_BUTTON_DPAD_UP, "dpad_dol": pygame.CONTROLLER_BUTTON_DPAD_DOWN,
                    "dpad_lewo": pygame.CONTROLLER_BUTTON_DPAD_LEFT, "dpad_prawo": pygame.CONTROLLER_BUTTON_DPAD_RIGHT}

    def read(self):
        pg = self.pg; pg.event.pump()
        if self.c is None or not self.c.attached():
            self.c = None
            if time.perf_counter() < self.next_scan: return None
            self.next_scan = time.perf_counter() + 2.0
            pg.joystick.quit(); pg.joystick.init()
            for i in range(pg.joystick.get_count()):
                if self.ctl.is_controller(i):
                    self.c = self.ctl.Controller(i); self.name = pg.joystick.Joystick(i).get_name(); break
            if self.c is None: return None
        c = self.c; a = lambda ax: c.get_axis(ax) / 32767.0
        osie = {"RT": a(pg.CONTROLLER_AXIS_TRIGGERRIGHT), "LT": a(pg.CONTROLLER_AXIS_TRIGGERLEFT)}
        osie.update(polosie("LX", a(pg.CONTROLLER_AXIS_LEFTX))); osie.update(polosie("LY", a(pg.CONTROLLER_AXIS_LEFTY)))
        osie.update(polosie("RX", a(pg.CONTROLLER_AXIS_RIGHTX))); osie.update(polosie("RY", a(pg.CONTROLLER_AXIS_RIGHTY)))
        return osie, {n for n, b in self.btn.items() if c.get_button(b)}

class Kontroler:
    def __init__(self): self.sdl = None; self.nazwa = ""
    def read(self):
        """(osie 0..1, wcisniete przyciski, polaczony)"""
        for i in range(4 if XI is not None else 0):
            st = XINPUT_STATE()
            if XI.XInputGetState(i, ctypes.byref(st)) == 0:
                g = st.Gamepad; self.nazwa = "Xbox"
                osie = {"RT": g.bRightTrigger / 255.0, "LT": g.bLeftTrigger / 255.0}
                osie.update(polosie("LX", g.sThumbLX / 32767.0)); osie.update(polosie("LY", -g.sThumbLY / 32767.0))
                osie.update(polosie("RX", g.sThumbRX / 32767.0)); osie.update(polosie("RY", -g.sThumbRY / 32767.0))
                return osie, {n for n, b in XBITS.items() if g.wButtons & b}, True
        if self.sdl is None: self.sdl = SdlPad()
        r = self.sdl.read()
        if r is None: return {}, set(), False
        osie, btn = r; self.nazwa = self.sdl.name
        return osie, btn, True

# ---------------------------------------------------------------- pamiec dla pluginu shhh.dlo
class OverlayMem:
    SIZE, LINES, LEN = 1024, 8, 96
    def __init__(self):
        self.m = mmap.mmap(-1, self.SIZE, tagname="Local\\ClaudeMXB_Overlay")
        self.seq = 0; self.hb = 0
        struct.pack_into("<I", self.m, 0, 0x4C564F43)
    def write(self, visible, ai, gaz, tyl, lines):
        ascii_ = lambda s: s.translate(str.maketrans("ąćęłńóśźżĄĆĘŁŃÓŚŹŻ°", "acelnoszzACELNOSZZ ")).encode("ascii", "replace")[:self.LEN - 1]
        self.seq = (self.seq + 1) | 1; struct.pack_into("<I", self.m, 4, self.seq)       # zapis trwa
        self.hb = (self.hb + 1) & 0xFFFFFFFF
        struct.pack_into("<IiiffI", self.m, 8, self.hb, int(visible), int(ai), gaz, tyl, min(len(lines), self.LINES))
        for i in range(self.LINES):
            b = ascii_(lines[i]) if i < len(lines) else b""
            self.m[32 + i * self.LEN: 32 + (i + 1) * self.LEN] = b.ljust(self.LEN, b"\0")
        self.seq += 1; struct.pack_into("<I", self.m, 4, self.seq)                        # gotowe

# ---------------------------------------------------------------- wiedza bota
def load_params(bike, gear):
    """Najlepsze parametry trzymania: osobny bieg (tryb pelny) -> bez biegu (pelny) -> tryb gaz. Pomija niewyuczone."""
    for name, mode in ((f"{bike}_bieg{gear}", "pelny"), (bike, "pelny"), (f"{bike}_gaz", "gaz")):
        f = MOTORY / name / "wheelie_state.json"
        if f.exists():
            st = json.loads(f.read_text())
            if st.get("best_score", 0.0) < 5: continue        # pusty/niewyuczony stan
            return name, mode, st["best"], st.get("best_score", 0.0)
    return None, None, None, 0.0

def update_wiedzy(repo, galaz="main", log=print):
    """Pobiera index.json z GitHuba; podmienia lokalny stan tylko, gdy rekord w repo jest wyzszy. Zwraca opis."""
    raw = f"https://raw.githubusercontent.com/{repo}/{galaz}/"
    get = lambda p: urllib.request.urlopen(urllib.request.Request(raw + p, headers={"User-Agent": "mxb-asysta"}), timeout=15).read()
    idx = json.loads(get("index.json"))
    nowe, lepsze, bez = [], [], 0
    stamp = time.strftime("%Y%m%d_%H%M%S")
    for name, meta in idx.get("motory", {}).items():
        if "/" in name or "\\" in name or ".." in name: continue          # tylko nazwy folderow
        local = MOTORY / name / "wheelie_state.json"
        loc_score = json.loads(local.read_text()).get("best_score", 0.0) if local.exists() else None
        if loc_score is not None and meta.get("rekord", 0.0) <= loc_score + 0.01: bez += 1; continue   # index ma rekord zaokraglony do 0,01
        st = json.loads(get(f"wiedza/{name}/wheelie_state.json"))
        if not isinstance(st.get("best"), dict) or not all(isinstance(v, (int, float)) for v in st["best"].values()):
            log(f"  pomijam {name}: zly format"); continue
        local.parent.mkdir(parents=True, exist_ok=True)
        if local.exists(): shutil.copy(local, local.with_name(f"wheelie_state.przed_update_{stamp}.json"))
        local.write_text(json.dumps(st, indent=1))
        (nowe if loc_score is None else lepsze).append(name)
        new_score = st.get("best_score", 0.0)
        log(f"  {name}: " + ("nowa wiedza" if loc_score is None else f"{loc_score:.0f} -> {new_score:.0f}"))
    return f"update: {len(nowe)} nowe, {len(lepsze)} lepsze, {bez} bez zmian (repo {idx.get('zaktualizowano', '?')})"

# ---------------------------------------------------------------- petla sterowania
MENU = [("gaz", "Gaz"), ("hamulec", "Hamulec tyl"), ("ai", "AI wl/wyl"), ("widok", "Pokaz/ukryj"),
        ("update", "Update wiedzy (GitHub)"), ("zamknij", "Zamknij")]

class Asysta:
    def __init__(self):
        self.t, self.p, self.pad, self.ov = Tele(), Pad(), Kontroler(), OverlayMem()
        self.ai = False; self.widok = True; self.running = True
        self.cfg = dict(DOMYSLNE)
        if CONF.exists():
            try: self.cfg.update(json.loads(CONF.read_text()))
            except ValueError: pass
        self.menu = False; self.sel = 0; self.bind = None; self.bind_base = {}
        self.prev = set(); self.msg = ""; self.msg_t = 0.0; self.upd_busy = False
        self.info = {}; self.base = []; self.p0 = None
        self.src = (None, None); self.P = None; self.mode = None; self.src_name = "-"; self.src_score = 0.0

    def save(self): CONF.write_text(json.dumps(self.cfg, indent=1))
    def flash(self, s, sec=4.0): self.msg, self.msg_t = s, time.perf_counter() + sec

    def wartosc(self, src, osie, btn, fg):
        """Wartosc 0..1 przypisanego zrodla (os pada, przycisk pada albo klawisz)."""
        typ, kod = src.split(":", 1)
        if typ == "os": v = osie.get(kod, 0.0); return 0.0 if v < 0.03 else min(1.0, v)
        if typ == "pad": return 1.0 if kod in btn else 0.0
        if typ == "klaw": return 1.0 if fg and key_down(int(kod)) else 0.0
        return 0.0

    def wejscia(self, osie, btn, fg):
        """Wszystko, co teraz jest wcisniete: 'klaw:<vk>' (tylko gdy gra na wierzchu), 'pad:<nazwa>', 'os:<nazwa>' (> 0,6)."""
        s = {f"pad:{b}" for b in btn} | {f"os:{k}" for k, v in osie.items() if v > 0.6}
        if fg:
            for vk in range(0x08, 0xFF):
                if vk in (0x10, 0x11, 0x12): continue
                if key_down(vk): s.add(f"klaw:{vk}")
        return s

    def obsluga(self, osie, btn, fg):
        teraz = self.wejscia(osie, btn, fg)
        nowe = teraz - self.prev; self.prev = teraz
        if self.bind:                                       # czekam na nowe wejscie do przypisania
            if f"klaw:{VK_ESC}" in nowe or "pad:kolko" in nowe or "pad:B" in nowe:
                self.bind = None; self.flash("przypisywanie anulowane"); return
            cand = [x for x in nowe if x != self.cfg["menu"] and x not in self.bind_base]
            if self.bind in ("gaz", "hamulec"):             # gaz/hamulec: najlepiej os (spust, galka)
                osi = [x for x in cand if x.startswith("os:")]; cand = osi or cand
            if cand:
                self.cfg[self.bind] = cand[0]; self.save()
                self.flash(f"{dict(MENU)[self.bind]} = {opis(cand[0])}"); self.bind = None
            return
        if self.cfg["menu"] in nowe: self.menu = not self.menu; self.widok = True; return
        if self.menu:
            up = {f"klaw:{VK_UP}", "pad:dpad_gora"} & nowe; down = {f"klaw:{VK_DOWN}", "pad:dpad_dol"} & nowe
            ok = {f"klaw:{VK_ENTER}", "pad:krzyzyk", "pad:A"} & nowe
            if f"klaw:{VK_ESC}" in nowe or "pad:kolko" in nowe or "pad:B" in nowe: self.menu = False; return
            if up: self.sel = (self.sel - 1) % len(MENU)
            if down: self.sel = (self.sel + 1) % len(MENU)
            if ok:
                k = MENU[self.sel][0]
                if k == "zamknij": self.menu = False
                elif k == "update": self.start_update()
                else:
                    self.bind = k
                    self.bind_base = set(teraz)            # co jest juz wcisniete (np. Enter) - pomijam
            return
        if self.cfg["ai"] in nowe: self.ai = not self.ai
        if self.cfg["widok"] in nowe: self.widok = not self.widok

    def start_update(self):
        if self.upd_busy: return
        self.upd_busy = True; self.flash("pobieram wiedze z GitHuba...", 60)
        def run():
            try:
                self.flash(update_wiedzy(self.cfg["github"], self.cfg.get("galaz", "main"), log=lambda s: None), 8)
                self.src = (None, None)                    # wczytaj parametry od nowa
            except Exception as e:
                self.flash(f"update nieudany: {type(e).__name__}", 8)
            finally:
                self.upd_busy = False
        threading.Thread(target=run, daemon=True).start()

    def linie(self, d, r, opis_ai, pad_ok):
        if self.menu:
            out = ["USTAWIENIA   [" + opis(self.cfg["menu"]) + "]"]
            for i, (k, nazwa) in enumerate(MENU):
                val = {"gaz": opis(self.cfg["gaz"]), "hamulec": opis(self.cfg["hamulec"]), "ai": opis(self.cfg["ai"]),
                       "widok": opis(self.cfg["widok"]), "update": self.cfg["github"].split("/")[-1], "zamknij": ""}[k]
                if self.bind == k: val = ">> wcisnij klawisz/przycisk/spust (Esc = anuluj)"
                out.append(f"{'>' if i == self.sel else ' '} {nazwa:<22} {val}")
            stopka = self.msg if time.perf_counter() < self.msg_t else "gora/dol, Enter/krzyzyk = wybierz, T/Esc = wyjdz"
            return out + [stopka]
        bike = (d or {}).get("bike_name") or (d or {}).get("bike_id") or "-"
        cel = f"{self.P['cel']:.0f}" if self.P else "-"
        out = [f"AI wheelie: {'WL' if self.ai else 'wyl'}   [{opis(self.cfg['ai'])}]",
               f"{bike}  bieg {(d or {}).get('gear', '-')}  {(d or {}).get('kmh', 0.0):.0f} km/h",
               f"kat {r:5.1f}   cel {cel}" + (f"   {opis_ai}" if opis_ai else ""),
               f"wiedza: {self.src_name}" + (f" (rekord {self.src_score:.0f})" if self.mode else ""),
               f"pad: {self.pad.nazwa}" if pad_ok else "pad: nie widze"]
        out.append(f">> {self.msg}" if time.perf_counter() < self.msg_t else
                   f"ustawienia: {opis(self.cfg['menu'])}   ukryj: {opis(self.cfg['widok'])}")
        return out

    def loop(self):
        last = -1
        while self.running:
            d = self.t.wait_new(last, 0.02)
            if d and "rpm" in d: last = d["count"]
            osie, btn, pad_ok = self.pad.read()
            fg = gra_na_wierzchu()
            self.obsluga(osie, btn, fg)
            g_pad = self.wartosc(self.cfg["gaz"], osie, btn, fg)
            h_pad = self.wartosc(self.cfg["hamulec"], osie, btn, fg)
            if self.bind in ("gaz", "hamulec"): g_pad = h_pad = 0.0     # w trakcie przypisywania nic nie jedzie
            gaz, tyl, r, opis_ai = g_pad, h_pad, 0.0, ""
            jazda = bool(d) and d.get("state") == 3
            if d and "pitch" in d:
                if d["front_contact"] and d["rear_contact"]:
                    self.base.append(d["pitch"]); self.base = self.base[-50:]
                    self.p0 = sum(self.base) / len(self.base)
                if self.p0 is not None: r = PITCH_SIGN * (d["pitch"] - self.p0)
                key = (d.get("bike_id"), d.get("gear"))
                if key != self.src:
                    self.src = key
                    self.src_name, self.mode, self.P, self.src_score = load_params(*key)
                    self.src_name = self.src_name or "brak wiedzy dla tego motoru/biegu"
            if self.ai and (not jazda or (d and d.get("crashed"))):
                self.ai = False                       # gleba / pauza / menu
            if self.ai and self.P and d:
                P = self.P; rv = PITCH_SIGN * d.get("pitch_v", 0.0); e = P["cel"] - r
                if self.mode == "gaz":
                    gaz = P["gaz0"]
                    tyl = clamp(P["kb"] * (r - P["cel"]) + P.get("kbd", 0.0) * rv, 0.0, 0.5)
                else:
                    gaz = clamp(P["gaz0"] + P["kp"] * e - P["kd"] * rv)
                    over = r - P["cel"] - P["margines"]
                    tyl = clamp(P["kb"] * over + 0.01 * max(0.0, rv)) if over > 0 else 0.0
                    if tyl > 0.05: gaz *= 0.5
                if r > P["cel"] + RATUNEK: gaz, tyl, opis_ai = 0.0, 0.6, "RATUNEK"
                if h_pad > 0.5: gaz, tyl, opis_ai = 0.0, h_pad, "Twoj hamulec"
            elif self.ai and not self.P:
                opis_ai = "brak wiedzy - AI nic nie robi"
            self.p.neutral(); self.p.set(gaz=gaz, tyl=tyl); self.p.send()
            lines = self.linie(d, r, opis_ai, pad_ok)
            self.ov.write(self.widok or self.menu, self.ai, gaz, tyl, lines)
            self.info = dict(lines=lines, ai=self.ai, gaz=gaz, tyl=tyl, widok=self.widok or self.menu)
            if not d: time.sleep(0.01)
        self.p.neutral(); self.p.send(); self.ov.write(False, False, 0.0, 0.0, [])

# ---------------------------------------------------------------- okienko Windows (opcjonalne, --okno)
def okno(a):
    import tkinter as tk
    root = tk.Tk(); root.overrideredirect(True); root.attributes("-topmost", True); root.attributes("-alpha", 0.85)
    root.geometry("+8+162"); root.configure(bg="#111318")
    head = tk.Label(root, font=("Segoe UI", 13, "bold"), bg="#111318", fg="#fff", anchor="w"); head.pack(fill="x", padx=10, pady=(8, 2))
    body = tk.Label(root, font=("Consolas", 11), bg="#111318", fg="#cfd3da", justify="left", anchor="w"); body.pack(fill="x", padx=10)
    cv = tk.Canvas(root, width=300, height=44, bg="#111318", highlightthickness=0); cv.pack(padx=10, pady=(4, 8))
    root.update_idletasks()
    hwnd = u32.GetParent(root.winfo_id())
    u32.SetWindowLongW(hwnd, -20, u32.GetWindowLongW(hwnd, -20) | 0x20 | 0x80000 | 0x80 | 0x08000000)
    def tick():
        i = a.info
        if i:
            if i["widok"]: root.deiconify()
            else: root.withdraw()
            head.config(text=i["lines"][0], fg="#5fd38d" if i["ai"] else "#e6e6e6")
            body.config(text="\n".join(i["lines"][1:]))
            cv.delete("all")
            for y, lab, v, col in ((2, "gaz", i["gaz"], "#5fd38d"), (24, "hamulec tył", i["tyl"], "#e07a6b")):
                cv.create_text(0, y + 8, text=lab, anchor="w", fill="#9aa0aa", font=("Segoe UI", 9))
                cv.create_rectangle(70, y, 300, y + 16, outline="#3a3f4b")
                cv.create_rectangle(70, y, 70 + 230 * v, y + 16, outline="", fill=col)
        root.after(50, tick)
    tick(); root.mainloop()

PLUGINY = ["shhh.dlo", "claude_telemetry.dlo", "claude_pad.dli", "shhh_data/RobotoMono-Regular.fnt"]

def znajdz_gre(sprawdz_pluginy=False):
    """Folder plugins MX Bikes ze Steama (domyslna biblioteka + libraryfolders.vdf). Z sprawdz_pluginy: tylko gdy sa pluginy."""
    import re, winreg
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
        if (pl.parent / "mxbikes.exe").exists():
            if not sprawdz_pluginy or all((pl / f).exists() for f in PLUGINY[:3]): return pl
            if sprawdz_pluginy: return None
    return None

def instaluj():
    pl = znajdz_gre()
    if pl is None:
        print("Nie znalazlem MX Bikes ze Steama. Skopiuj recznie folder 'plugin' z repo do MX Bikes\\plugins."); return
    src = BUNDLE / "plugin"
    (pl / "shhh_data").mkdir(parents=True, exist_ok=True)
    for f in PLUGINY:
        try: shutil.copy(src / f, pl / f); print(f"  {f} -> {pl}")
        except PermissionError: print(f"  {f}: plik zajety (zamknij gre i uruchom jeszcze raz)")
    print("Gotowe. Uruchom gre od nowa, potem w Controls przypisz gaz i hamulec tylny do Claude Pad:")
    print("  shhh.exe --bind gaz    (i w ciagu 15 s kliknij Throttle)")
    print("  shhh.exe --bind tyl    (i w ciagu 15 s kliknij Rear brake)")

def bind(axis, sec=15.0):
    p = Pad(); t0 = time.perf_counter()
    print(f"Ruszam osią '{axis}' Claude Pad przez {sec:.0f} s - kliknij akcję w Controls i poczekaj.")
    while (el := time.perf_counter() - t0) < sec:
        p.neutral(); p.set(**{axis: 0.5 - 0.5 * math.cos(el * math.pi)}); p.send(); time.sleep(0.01)
    p.neutral(); p.send(); print("koniec")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--bind", choices=["gaz", "tyl"], help="rusza osią Claude Pad do przypisania w grze")
    ap.add_argument("--okno", action="store_true", help="dodatkowo okienko Windows (gdy gra w oknie)")
    ap.add_argument("--update", action="store_true", help="tylko update wiedzy z GitHuba")
    ap.add_argument("--instaluj", action="store_true", help="kopiuje pluginy (shhh, telemetria, Claude Pad) do folderu gry")
    a = ap.parse_args()
    if a.bind: bind(a.bind); sys.exit()
    if a.instaluj: instaluj(); sys.exit()
    cfg = dict(DOMYSLNE)
    if CONF.exists(): cfg.update(json.loads(CONF.read_text()))
    if a.update:
        print(update_wiedzy(cfg["github"], cfg.get("galaz", "main"))); sys.exit()
    if not any(MOTORY.glob("*/wheelie_state.json")):             # pierwsze uruchomienie: pobierz wiedze
        print("Brak wiedzy - pobieram z GitHuba...", flush=True)
        try: print(update_wiedzy(cfg["github"], cfg.get("galaz", "main")))
        except Exception as e: print(f"  nie udalo sie ({type(e).__name__}); AI bez wiedzy nic nie zrobi")
    if FROZEN and not znajdz_gre(sprawdz_pluginy=True):
        print("Uwaga: w folderze gry brakuje pluginow - uruchom 'shhh.exe --instaluj' i zrestartuj gre.", flush=True)
    asy = Asysta()
    if a.okno:
        th = threading.Thread(target=asy.loop, daemon=True); th.start()
        try: okno(asy)
        finally: asy.running = False; th.join(1.0)
    else:
        print("Asysta działa (nakładka w grze: shhh.dlo). Ctrl+C kończy.", flush=True)
        try: asy.loop()
        except KeyboardInterrupt: pass
        finally: asy.running = False; asy.p.neutral(); asy.p.send(); asy.ov.write(False, False, 0.0, 0.0, [])
