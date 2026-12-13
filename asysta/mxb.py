"""Dostep do pluginow claude_telemetry.dlo (odczyt) i claude_pad.dli (sterowanie) przez pamiec wspoldzielona."""
import mmap, struct, time

# SPluginsBikeData_t (mxb_example.c, interfejs 9) - 48 pol po 4 bajty
BIKE_FMT = "<iffiff3f3f3f9f3f3f2f2fifffff2f2i2ffi"
BIKE_FIELDS = ("rpm eng_temp water_temp gear fuel speed px py pz vx vy vz ax ay az "
               "r00 r01 r02 r10 r11 r12 r20 r21 r22 yaw pitch roll yaw_v pitch_v roll_v "
               "susp_f susp_r suspv_f suspv_r crashed steer throttle front_brake rear_brake clutch "
               "wheel_f wheel_r mat_f mat_r brake_p_f brake_p_r steer_torque standing").split()
assert struct.calcsize(BIKE_FMT) == 192 and len(BIKE_FIELDS) == 48
STATES = {0: "brak eventu", 1: "event (menu)", 2: "na torze (pauza)", 3: "jazda"}


class Tele:
    def __init__(self):
        self.m = mmap.mmap(-1, 4096, tagname="Local\\ClaudeMXB_Tele")

    def read(self):
        """Spojny odczyt (seqlock). Zwraca slownik albo None, jesli plugin jeszcze nic nie zapisal."""
        m = self.m
        for _ in range(50):
            s1 = struct.unpack_from("<I", m, 4)[0]
            if s1 & 1:
                continue
            raw = bytes(m[0:1460])
            if struct.unpack_from("<I", m, 4)[0] == s1:
                break
        else:
            return None
        magic, seq, ver, state, t, pos, size, count = struct.unpack_from("<IIIiffiI", raw, 0)
        if magic != 0x42584D43:
            return None
        d = {"state": state, "time": t, "trackpos": pos, "count": count, "datasize": size}
        if size >= 192:
            d.update(zip(BIKE_FIELDS, struct.unpack_from(BIKE_FMT, raw, 32)))
            d["kmh"] = d["speed"] * 3.6
            d["front_contact"] = d["mat_f"] != 0
            d["rear_contact"] = d["mat_r"] != 0
        if struct.unpack_from("<i", raw, 1312)[0] >= 652:
            s = lambda o: raw[o:o + 100].split(b"\0")[0].decode("latin1")
            d["rider"], d["bike_id"], d["bike_name"] = s(288), s(388), s(488)
            d["gears"], d["max_rpm"], d["limiter"], d["shift_rpm"] = struct.unpack_from("<4i", raw, 288 + 300)
            d["category"], d["track_id"], d["track"] = s(288 + 344), s(288 + 444), s(288 + 544)
        return d

    def wait_new(self, last_count, timeout=0.2):
        """Czeka na nowa probke telemetrii (plugin pisze 100x/s)."""
        end = time.perf_counter() + timeout
        while time.perf_counter() < end:
            d = self.read()
            if d and d["count"] != last_count:
                return d
            time.sleep(0.002)
        return self.read()


AXES = {"kierownica": 0, "gaz": 1, "przod": 2, "tyl": 3, "sprzeglo": 4, "jezdziec": 5}
SIGNED = {0, 5}


class Pad:
    """Wirtualny kontroler. Wartosci: kierownica/jezdziec -1..1, reszta 0..1. Trzeba wywolywac send() co < 300 ms."""

    def __init__(self):
        self.m = mmap.mmap(-1, 256, tagname="Local\\ClaudeMXB_Pad")
        self.hb = 0
        self.axes = [0.0] * 6
        self.buttons = [0] * 16
        struct.pack_into("<I", self.m, 0, 0x44415043)

    def set(self, **kw):
        for k, v in kw.items():
            a = AXES[k]
            lo = -1.0 if a in SIGNED else 0.0
            self.axes[a] = max(lo, min(1.0, float(v)))

    def button(self, i, on):
        self.buttons[i] = 1 if on else 0

    def neutral(self):
        self.axes = [0.0] * 6
        self.buttons = [0] * 16

    def send(self):
        self.hb = (self.hb + 1) & 0xFFFFFFFF
        struct.pack_into("<6h", self.m, 8, *[int(round(v * 32767)) for v in self.axes])
        struct.pack_into("<16B", self.m, 20, *self.buttons)
        struct.pack_into("<I", self.m, 4, self.hb)
