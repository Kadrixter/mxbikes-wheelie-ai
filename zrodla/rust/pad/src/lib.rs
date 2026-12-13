//! claude_pad.dli - plugin wejscia MX Bikes (interfejs PiBoSo input v3): wirtualny kontroler "Claude Pad".
//! Stan bierze z pamieci wspoldzielonej "Local\ClaudeMXB_Pad" (256 B), zapisywanej przez bota w Pythonie:
//!    0 u32 magic 'CPAD'   4 u32 heartbeat (bot zwieksza przy kazdym zapisie)
//!    8 i16 osie[6]: 0 kierownica (-32767..32767), 1 gaz, 2 hamulec przedni, 3 hamulec tylny, 4 sprzeglo (0..32767),
//!                   5 jezdziec przod/tyl (-32767..32767)
//!   20 u8 przyciski[16]
//! Jesli heartbeat nie zmienia sie przez 300 ms (bot nie dziala), kontroler wraca do spoczynku (gaz 0, przyciski 0).
#![allow(non_snake_case, clippy::missing_safety_doc)]
use std::ffi::{c_int, c_void};
use std::ptr;

#[link(name = "kernel32")]
extern "system" {
    fn CreateFileMappingW(h: isize, attr: *const c_void, prot: u32, hi: u32, lo: u32, name: *const u16) -> isize;
    fn MapViewOfFile(h: isize, access: u32, hi: u32, lo: u32, n: usize) -> *mut c_void;
    fn GetTickCount64() -> u64;
}

#[repr(C)]
pub struct SControllerInfo {
    name: [u8; 100],
    uuid: [u8; 37],
    id: c_int,
    num_axis: i8,
    axis_range: [[i16; 3]; 6],
    num_sliders: i8,
    slider_range: [i16; 6],
    num_buttons: i8,
    num_pov: i8,
    num_dials: i8,
    dial_range: [i8; 8],
}

#[repr(C)]
pub struct SControllerData {
    axis: [i16; 6],
    slider: [i16; 6],
    button: [i8; 32],
    pov: [u16; 2],
    dial: [i8; 8],
}

const SIZE: usize = 256;
const ID: c_int = 0x434C_4144; // "CLAD"
const NUM_AXIS: usize = 6;
const NUM_BUTTONS: usize = 16;
const RANGES: [[i16; 3]; 6] = [
    [-32767, 32767, 0], // kierownica
    [0, 32767, 0],      // gaz
    [0, 32767, 0],      // hamulec przedni
    [0, 32767, 0],      // hamulec tylny
    [0, 32767, 0],      // sprzeglo
    [-32767, 32767, 0], // jezdziec przod/tyl
];

static mut BASE: *mut u8 = ptr::null_mut();
static mut LAST_HB: u32 = 0;
static mut LAST_CHANGE: u64 = 0;

unsafe fn base() -> *mut u8 {
    if BASE.is_null() {
        let name: Vec<u16> = "Local\\ClaudeMXB_Pad".encode_utf16().chain(std::iter::once(0)).collect();
        let h = CreateFileMappingW(-1, ptr::null(), 4, 0, SIZE as u32, name.as_ptr());
        if h != 0 {
            let p = MapViewOfFile(h, 0xF001F, 0, 0, SIZE) as *mut u8;
            if !p.is_null() { BASE = p; }
        }
    }
    BASE
}

#[no_mangle] pub extern "C" fn Version() -> c_int { 3 }
#[no_mangle] pub unsafe extern "C" fn Startup() -> c_int { base(); 0 }
#[no_mangle] pub extern "C" fn Shutdown() {}
#[no_mangle] pub extern "C" fn Update() {}
#[no_mangle] pub extern "C" fn Reset() {}
#[no_mangle] pub extern "C" fn GetNumControllers() -> c_int { 1 }

#[no_mangle] pub unsafe extern "C" fn GetControllerInfo(index: c_int, info: *mut SControllerInfo) -> c_int {
    if index != 0 || info.is_null() { return 0; }
    ptr::write_bytes(info as *mut u8, 0, std::mem::size_of::<SControllerInfo>());
    let i = &mut *info;
    let name = b"Claude Pad";
    i.name[..name.len()].copy_from_slice(name);
    let uuid = b"c1a0de00-6d78-4b00-8000-436c61756465";
    i.uuid[..uuid.len()].copy_from_slice(uuid);
    i.id = ID;
    i.num_axis = NUM_AXIS as i8;
    i.axis_range = RANGES;
    i.num_buttons = NUM_BUTTONS as i8;
    0
}

#[no_mangle] pub unsafe extern "C" fn GetControllerData(id: c_int, data: *mut SControllerData) -> c_int {
    if data.is_null() { return 0; }
    ptr::write_bytes(data as *mut u8, 0, std::mem::size_of::<SControllerData>());
    let d = &mut *data;
    d.pov = [0xFFFF, 0xFFFF];
    if id != ID { return 0; }
    let b = base();
    if b.is_null() || ptr::read_volatile(b as *const u32) != 0x4441_5043 /* 'CPAD' */ { return 0; }
    let hb = ptr::read_volatile(b.add(4) as *const u32);
    let now = GetTickCount64();
    if hb != LAST_HB { LAST_HB = hb; LAST_CHANGE = now; }
    if now.wrapping_sub(LAST_CHANGE) > 300 { return 0; } // bot nie odpowiada: spoczynek
    for a in 0..NUM_AXIS {
        let v = ptr::read_volatile(b.add(8 + 2 * a) as *const i16);
        d.axis[a] = v.clamp(RANGES[a][0], RANGES[a][1]);
    }
    for k in 0..NUM_BUTTONS {
        d.button[k] = if ptr::read_volatile(b.add(20 + k)) != 0 { 1 } else { 0 };
    }
    0
}

#[cfg(test)]
mod t {
    #[test]
    fn layout() {
        assert_eq!(std::mem::size_of::<super::SControllerInfo>(), 208);
        assert_eq!(std::mem::size_of::<super::SControllerData>(), 68);
    }
}
