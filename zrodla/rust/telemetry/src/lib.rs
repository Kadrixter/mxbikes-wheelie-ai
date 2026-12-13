//! claude_telemetry.dlo - plugin wyjscia MX Bikes (interfejs PiBoSo v9, mod data v8).
//! Kopiuje dane z gry do pamieci wspoldzielonej "Local\ClaudeMXB_Tele" (4096 B), czytanej przez bota w Pythonie.
//!
//! Uklad pamieci (little-endian):
//!   0  u32 magic 'CMXB'      4  u32 seq (seqlock: nieparzysty = trwa zapis)   8  u32 wersja ukladu = 1
//!  12  i32 stan (0 brak, 1 event, 2 na torze, 3 symulacja biegnie)
//!  16  f32 czas na torze [s]  20  f32 pozycja na linii srodkowej 0..1
//!  24  i32 rozmiar danych motoru  28  u32 licznik probek
//!  32  SPluginsBikeData_t (do 256 B)
//! 288  SPluginsBikeEvent_t (do 1024 B)   1312 i32 rozmiar eventu
//! 1316 SPluginsBikeSession_t (do 128 B)  1444 i32 rozmiar sesji
#![allow(non_snake_case, clippy::missing_safety_doc)]
use std::ffi::{c_char, c_int, c_void};
use std::ptr;
use std::sync::atomic::{fence, Ordering};

#[link(name = "kernel32")]
extern "system" {
    fn CreateFileMappingW(h: isize, attr: *const c_void, prot: u32, hi: u32, lo: u32, name: *const u16) -> isize;
    fn MapViewOfFile(h: isize, access: u32, hi: u32, lo: u32, n: usize) -> *mut c_void;
}

const SIZE: usize = 4096;
const OFF_BIKE: usize = 32;
const OFF_EVENT: usize = 288;
const OFF_EVENT_SIZE: usize = 1312;
const OFF_SESSION: usize = 1316;
const OFF_SESSION_SIZE: usize = 1444;

static mut BASE: *mut u8 = ptr::null_mut();
static mut COUNT: u32 = 0;

unsafe fn base() -> *mut u8 {
    if BASE.is_null() {
        let name: Vec<u16> = "Local\\ClaudeMXB_Tele".encode_utf16().chain(std::iter::once(0)).collect();
        let h = CreateFileMappingW(-1, ptr::null(), 4 /*PAGE_READWRITE*/, 0, SIZE as u32, name.as_ptr());
        if h != 0 {
            let p = MapViewOfFile(h, 0xF001F /*FILE_MAP_ALL_ACCESS*/, 0, 0, SIZE) as *mut u8;
            if !p.is_null() {
                ptr::write_volatile(p as *mut u32, 0x42584D43);
                ptr::write_volatile(p.add(8) as *mut u32, 1);
                BASE = p;
            }
        }
    }
    BASE
}

unsafe fn begin(b: *mut u8) {
    let s = b.add(4) as *mut u32;
    ptr::write_volatile(s, ptr::read_volatile(s).wrapping_add(1) | 1);
    fence(Ordering::SeqCst);
}
unsafe fn end(b: *mut u8) {
    fence(Ordering::SeqCst);
    let s = b.add(4) as *mut u32;
    ptr::write_volatile(s, ptr::read_volatile(s).wrapping_add(1));
}
unsafe fn copy(b: *mut u8, off: usize, max: usize, src: *const c_void, n: c_int) -> i32 {
    let n = if n < 0 { 0 } else { (n as usize).min(max) };
    if !src.is_null() && n > 0 {
        ptr::copy_nonoverlapping(src as *const u8, b.add(off), n);
    }
    n as i32
}
unsafe fn set_state(st: i32) {
    let b = base();
    if b.is_null() { return; }
    begin(b);
    ptr::write_volatile(b.add(12) as *mut i32, st);
    end(b);
}

#[no_mangle] pub extern "C" fn GetModID() -> *const c_char { b"mxbikes\0".as_ptr() as *const c_char }
#[no_mangle] pub extern "C" fn GetModDataVersion() -> c_int { 8 }
#[no_mangle] pub extern "C" fn GetInterfaceVersion() -> c_int { 9 }

/// 0 = 100 Hz
#[no_mangle] pub unsafe extern "C" fn Startup(_save_path: *const c_char) -> c_int { base(); set_state(0); 0 }
#[no_mangle] pub unsafe extern "C" fn Shutdown() { set_state(0); }

#[no_mangle] pub unsafe extern "C" fn EventInit(data: *const c_void, size: c_int) {
    let b = base();
    if b.is_null() { return; }
    begin(b);
    let n = copy(b, OFF_EVENT, 1024, data, size);
    ptr::write_volatile(b.add(OFF_EVENT_SIZE) as *mut i32, n);
    ptr::write_volatile(b.add(12) as *mut i32, 1);
    end(b);
}
#[no_mangle] pub unsafe extern "C" fn EventDeinit() { set_state(0); }

#[no_mangle] pub unsafe extern "C" fn RunInit(data: *const c_void, size: c_int) {
    let b = base();
    if b.is_null() { return; }
    begin(b);
    let n = copy(b, OFF_SESSION, 128, data, size);
    ptr::write_volatile(b.add(OFF_SESSION_SIZE) as *mut i32, n);
    ptr::write_volatile(b.add(12) as *mut i32, 2);
    end(b);
}
#[no_mangle] pub unsafe extern "C" fn RunDeinit() { set_state(1); }
#[no_mangle] pub unsafe extern "C" fn RunStart() { set_state(3); }
#[no_mangle] pub unsafe extern "C" fn RunStop() { set_state(2); }

#[no_mangle] pub unsafe extern "C" fn RunTelemetry(data: *const c_void, size: c_int, time: f32, pos: f32) {
    let b = base();
    if b.is_null() { return; }
    COUNT = COUNT.wrapping_add(1);
    begin(b);
    ptr::write_volatile(b.add(16) as *mut f32, time);
    ptr::write_volatile(b.add(20) as *mut f32, pos);
    let n = copy(b, OFF_BIKE, 256, data, size);
    ptr::write_volatile(b.add(24) as *mut i32, n);
    ptr::write_volatile(b.add(28) as *mut u32, COUNT);
    end(b);
}
