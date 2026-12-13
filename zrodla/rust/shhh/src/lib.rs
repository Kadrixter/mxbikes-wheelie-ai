//! shhh.dlo - nakladka asystenta wheelie rysowana w MX Bikes (interfejs PiBoSo v9, funkcje Draw).
//!
//! Tresc pisze asysta.py do pamieci wspoldzielonej "Local\ClaudeMXB_Overlay" (1024 B, little-endian):
//!    0 u32 magic 'COVL'   4 u32 seq (seqlock: nieparzysty = trwa zapis)   8 u32 heartbeat
//!   12 i32 widoczna      16 i32 AI wlaczone   20 f32 gaz 0..1   24 f32 hamulec tyl 0..1
//!   28 i32 liczba linii  32 linie: 8 x 96 B (ASCII, zakonczone zerem); linia 0 = naglowek
//!
//! Wyglad ustawia plik plugins\shhh.ini (wczytywany ponownie po zmianie, bez restartu gry).
#![allow(non_snake_case, clippy::missing_safety_doc)]
use std::ffi::{c_char, c_int, c_void};
use std::ptr;
use std::sync::atomic::{fence, Ordering};
use std::time::{Instant, SystemTime};

#[link(name = "kernel32")]
extern "system" {
    fn CreateFileMappingW(h: isize, attr: *const c_void, prot: u32, hi: u32, lo: u32, name: *const u16) -> isize;
    fn MapViewOfFile(h: isize, access: u32, hi: u32, lo: u32, n: usize) -> *mut c_void;
}

const SIZE: usize = 1024;
const LINES: usize = 8;
const LINE_LEN: usize = 96;

#[repr(C)]
#[derive(Clone, Copy)]
struct Quad { pos: [[f32; 2]; 4], sprite: c_int, color: u32 }
#[repr(C)]
#[derive(Clone, Copy)]
struct Str { text: [u8; 100], pos: [f32; 2], font: c_int, size: f32, justify: c_int, color: u32 }

const Q0: Quad = Quad { pos: [[0.0; 2]; 4], sprite: 0, color: 0 };
const S0: Str = Str { text: [0; 100], pos: [0.0; 2], font: 1, size: 0.02, justify: 0, color: 0 };

struct Cfg {
    x: f32, y: f32, w: f32, scale: f32, font_size: f32,
    bg: u32, bg_alpha: f32, text: u32, head_off: u32, head_on: u32, gas: u32, brake: u32, bar_bg: u32,
    bars: bool, show_without_bot: bool,
}
impl Default for Cfg {
    fn default() -> Self {
        Cfg { x: 0.005, y: 0.15, w: 0.24, scale: 1.0, font_size: 0.019,
              bg: 0x111318, bg_alpha: 0.75, text: 0xCFD3DA, head_off: 0xFFFFFF, head_on: 0x5FD38D,
              gas: 0x5FD38D, brake: 0xE07A6B, bar_bg: 0x3A3F4B, bars: true, show_without_bot: false }
    }
}

static mut BASE: *mut u8 = ptr::null_mut();
static mut QUADS: [Quad; 8] = [Q0; 8];
static mut STRS: [Str; 12] = [S0; 12];
static mut CFG: Option<Cfg> = None;
static mut INI_PATH: String = String::new();
static mut INI_MTIME: Option<SystemTime> = None;
static mut LAST_CHECK: Option<Instant> = None;
static mut HB_LAST: u32 = 0;
static mut HB_SEEN: Option<Instant> = None;
static FONTS: &[u8] = b"shhh_data\\RobotoMono-Regular.fnt\0\0";
static SPRITES: &[u8] = b"\0\0";

unsafe fn base() -> *mut u8 {
    if BASE.is_null() {
        let name: Vec<u16> = "Local\\ClaudeMXB_Overlay".encode_utf16().chain(std::iter::once(0)).collect();
        let h = CreateFileMappingW(-1, ptr::null(), 4, 0, SIZE as u32, name.as_ptr());
        if h != 0 {
            let p = MapViewOfFile(h, 0xF001F, 0, 0, SIZE) as *mut u8;
            if !p.is_null() { BASE = p; }
        }
    }
    BASE
}

/// "RRGGBB" -> 0xRRGGBB
fn hex(s: &str) -> Option<u32> { u32::from_str_radix(s.trim().trim_start_matches('#'), 16).ok() }
/// RGB + przezroczystosc 0..1 -> ABGR dla gry
fn abgr(rgb: u32, alpha: f32) -> u32 {
    let a = (alpha.clamp(0.0, 1.0) * 255.0).round() as u32;
    let (r, g, b) = ((rgb >> 16) & 0xFF, (rgb >> 8) & 0xFF, rgb & 0xFF);
    (a << 24) | (b << 16) | (g << 8) | r
}

const INI_DEFAULT: &str = "; Nakladka asystenta wheelie (shhh.dlo). Zmiany dzialaja od razu, bez restartu gry.\r\n\
; Pozycje i rozmiary: ulamek ekranu (0,0 = lewy gorny rog, 1,1 = prawy dolny).\r\n\
x=0.005\r\ny=0.15\r\nszerokosc=0.24\r\nskala=1.0\r\nczcionka=0.019\r\n\
; Kolory RRGGBB (hex). Przezroczystosc tla: 0 = niewidoczne, 1 = pelne.\r\n\
tlo=111318\r\ntlo_przezroczystosc=0.75\r\ntekst=CFD3DA\r\nnaglowek=FFFFFF\r\nnaglowek_ai=5FD38D\r\n\
gaz=5FD38D\r\nhamulec=E07A6B\r\npasek_tlo=3A3F4B\r\n\
; paski gazu i hamulca: 1 = pokaz, 0 = ukryj\r\npaski=1\r\n\
; 1 = pokaz ramke tez wtedy, gdy asysta.py nie dziala\r\npokaz_bez_bota=0\r\n";

unsafe fn load_cfg() {
    let mut c = Cfg::default();
    if INI_PATH.is_empty() { CFG = Some(c); return; }
    let txt = match std::fs::read_to_string(&INI_PATH) {
        Ok(t) => t,
        Err(_) => { let _ = std::fs::write(&INI_PATH, INI_DEFAULT); INI_DEFAULT.to_string() }
    };
    for line in txt.lines() {
        let line = line.trim();
        if line.starts_with(';') || line.starts_with('#') { continue; }
        let Some((k, v)) = line.split_once('=') else { continue };
        let (k, v) = (k.trim().to_lowercase(), v.trim());
        let f = v.replace(',', ".").parse::<f32>().ok();
        match k.as_str() {
            "x" => if let Some(f) = f { c.x = f },
            "y" => if let Some(f) = f { c.y = f },
            "szerokosc" => if let Some(f) = f { c.w = f },
            "skala" => if let Some(f) = f { c.scale = f.max(0.2) },
            "czcionka" => if let Some(f) = f { c.font_size = f },
            "tlo" => if let Some(h) = hex(v) { c.bg = h },
            "tlo_przezroczystosc" => if let Some(f) = f { c.bg_alpha = f },
            "tekst" => if let Some(h) = hex(v) { c.text = h },
            "naglowek" => if let Some(h) = hex(v) { c.head_off = h },
            "naglowek_ai" => if let Some(h) = hex(v) { c.head_on = h },
            "gaz" => if let Some(h) = hex(v) { c.gas = h },
            "hamulec" => if let Some(h) = hex(v) { c.brake = h },
            "pasek_tlo" => if let Some(h) = hex(v) { c.bar_bg = h },
            "paski" => c.bars = v != "0",
            "pokaz_bez_bota" => c.show_without_bot = v != "0",
            _ => {}
        }
    }
    CFG = Some(c);
}

unsafe fn maybe_reload() {
    let now = Instant::now();
    if let Some(t) = LAST_CHECK { if now.duration_since(t).as_millis() < 500 { return; } }
    LAST_CHECK = Some(now);
    let m = std::fs::metadata(&INI_PATH).and_then(|m| m.modified()).ok();
    if CFG.is_none() || m != INI_MTIME { INI_MTIME = m; load_cfg(); INI_MTIME = std::fs::metadata(&INI_PATH).and_then(|m| m.modified()).ok(); }
}

fn rect(x: f32, y: f32, w: f32, h: f32, color: u32) -> Quad {
    // lewy gorny, lewy dolny, prawy dolny, prawy gorny (przeciwnie do wskazowek zegara)
    Quad { pos: [[x, y], [x, y + h], [x + w, y + h], [x + w, y]], sprite: 0, color }
}
fn text(s: &[u8], x: f32, y: f32, size: f32, color: u32) -> Str {
    let mut t = [0u8; 100];
    let n = s.iter().position(|&b| b == 0).unwrap_or(s.len()).min(99);
    t[..n].copy_from_slice(&s[..n]);
    Str { text: t, pos: [x, y], font: 1, size, justify: 0, color }
}

#[no_mangle] pub extern "C" fn GetModID() -> *const c_char { b"mxbikes\0".as_ptr() as *const c_char }
#[no_mangle] pub extern "C" fn GetModDataVersion() -> c_int { 8 }
#[no_mangle] pub extern "C" fn GetInterfaceVersion() -> c_int { 9 }

#[no_mangle] pub unsafe extern "C" fn Startup(_save_path: *const c_char) -> c_int {
    // plugins\shhh.ini obok tego .dlo
    let mut buf = [0u16; 520];
    extern "system" {
        fn GetModuleHandleExW(flags: u32, addr: *const c_void, h: *mut isize) -> i32;
        fn GetModuleFileNameW(h: isize, buf: *mut u16, n: u32) -> u32;
    }
    let mut h: isize = 0;
    if GetModuleHandleExW(0x4 | 0x2, Startup as *const c_void, &mut h) != 0 {
        let n = GetModuleFileNameW(h, buf.as_mut_ptr(), buf.len() as u32) as usize;
        let path = String::from_utf16_lossy(&buf[..n]);
        if let Some(i) = path.rfind('\\') { INI_PATH = format!("{}\\shhh.ini", &path[..i]); }
    }
    base();
    load_cfg();
    3 // 10 Hz; telemetrii i tak nie czytamy (robi to claude_telemetry.dlo), -1 mogloby wylaczyc caly plugin
}
#[no_mangle] pub unsafe extern "C" fn Shutdown() {}

#[no_mangle] pub unsafe extern "C" fn DrawInit(num_sprites: *mut c_int, sprite_name: *mut *const c_char,
                                               num_fonts: *mut c_int, font_name: *mut *const c_char) -> c_int {
    *num_sprites = 0;
    *sprite_name = SPRITES.as_ptr() as *const c_char;
    *num_fonts = 1;
    *font_name = FONTS.as_ptr() as *const c_char;
    0
}

#[no_mangle] pub unsafe extern "C" fn Draw(_state: c_int, num_quads: *mut c_int, quads: *mut *mut c_void,
                                           num_strings: *mut c_int, strings: *mut *mut c_void) {
    *num_quads = 0;
    *num_strings = 0;
    maybe_reload();
    let Some(c) = CFG.as_ref() else { return };
    let b = base();
    if b.is_null() { return; }
    // spojny odczyt (seqlock)
    let mut snap = [0u8; SIZE];
    let mut ok = false;
    for _ in 0..20 {
        let s1 = ptr::read_volatile(b.add(4) as *const u32);
        if s1 & 1 != 0 { continue; }
        fence(Ordering::SeqCst);
        ptr::copy_nonoverlapping(b, snap.as_mut_ptr(), SIZE);
        fence(Ordering::SeqCst);
        if ptr::read_volatile(b.add(4) as *const u32) == s1 { ok = true; break; }
    }
    if !ok { return; }
    let rd_u32 = |o: usize| u32::from_le_bytes(snap[o..o + 4].try_into().unwrap());
    let rd_f32 = |o: usize| f32::from_le_bytes(snap[o..o + 4].try_into().unwrap());
    let magic_ok = rd_u32(0) == 0x4C564F43; // 'COVL'
    // czy asysta.py zyje (heartbeat zmienia sie co klatke petli)
    let hb = rd_u32(8);
    let now = Instant::now();
    if hb != HB_LAST || HB_SEEN.is_none() { HB_LAST = hb; HB_SEEN = Some(now); }
    let alive = magic_ok && HB_SEEN.map(|t| now.duration_since(t).as_millis() < 1500).unwrap_or(false);
    if !alive && !c.show_without_bot { return; }
    if alive && rd_u32(12) == 0 { return; } // ukryta klawiszem
    let ai = alive && rd_u32(16) != 0;
    let nl = if alive { (rd_u32(28) as usize).min(LINES) } else { 0 };

    let sc = c.scale;
    let fs = c.font_size * sc;
    let lh = fs * 1.25;
    let pad = 0.006 * sc;
    let w = c.w * sc;
    let bar_h = fs * 0.75;
    let n_text = if alive { nl.max(1) } else { 1 };
    let bars_h = if c.bars && alive { 2.0 * (bar_h + pad) } else { 0.0 };
    let h = pad * 2.0 + n_text as f32 * lh + bars_h;

    let mut nq = 0usize;
    let mut ns = 0usize;
    QUADS[nq] = rect(c.x, c.y, w, h, abgr(c.bg, c.bg_alpha)); nq += 1;
    let mut y = c.y + pad;
    if !alive {
        STRS[ns] = text(b"asysta.py nie dziala", c.x + pad, y, fs, abgr(c.text, 1.0)); ns += 1;
    } else {
        for i in 0..nl {
            let o = 32 + i * LINE_LEN;
            let col = if i == 0 { if ai { c.head_on } else { c.head_off } } else { c.text };
            let size = if i == 0 { fs * 1.15 } else { fs };
            STRS[ns] = text(&snap[o..o + LINE_LEN], c.x + pad, y, size, abgr(col, 1.0)); ns += 1;
            y += if i == 0 { lh * 1.1 } else { lh };
        }
        if c.bars {
            let label_w = 0.07 * sc;
            let bw = w - 2.0 * pad - label_w;
            for (k, (name, val, col)) in [(&b"gaz"[..], rd_f32(20), c.gas), (&b"hamulec tyl"[..], rd_f32(24), c.brake)].iter().enumerate() {
                let by = y + pad * 0.5 + k as f32 * (bar_h + pad);
                STRS[ns] = text(name, c.x + pad, by - fs * 0.1, fs * 0.85, abgr(c.text, 0.85)); ns += 1;
                let bx = c.x + pad + label_w;
                QUADS[nq] = rect(bx, by, bw, bar_h, abgr(c.bar_bg, 0.9)); nq += 1;
                let v = if val.is_finite() { val.clamp(0.0, 1.0) } else { 0.0 };
                if v > 0.0 { QUADS[nq] = rect(bx, by, bw * v, bar_h, abgr(*col, 1.0)); nq += 1; }
            }
        }
    }
    *num_quads = nq as c_int;
    *quads = ptr::addr_of_mut!(QUADS) as *mut c_void;
    *num_strings = ns as c_int;
    *strings = ptr::addr_of_mut!(STRS) as *mut c_void;
}
