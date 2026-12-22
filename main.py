import ctypes, io, json, math, os, queue, struct sys, time, wave, winsound
import tkinter as tk
from ctypes import POINTER, cast, byref, c_void_p, c_int, c_long, c_uint, c_ubyte, Structure

mport pystray
from comtypes import CLSCTX_ALL
from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
try:
    from pycaw.pycaw import IAudioMeterInformation
except Exception:
    IAudioMeterInformation = None
from PIL import Image, ImageDraw, ImageChops
from pynput import keyboard, mouse

# ---------------------------------------------------------------- Einstellungen
SETTINGS_DIR = os.path.join(os.environ.get("APPDATA", os.path.expanduser("~")), "quickHotkeys")
SETTINGS_FILE = os.path.join(SETTINGS_DIR, "settings.json")
DEFAULT_HOTKEY = ["ctrl", "alt", "vk:77"]  # Strg + Alt + M

ICON_SIZE = 64
MARGIN = 16
RED = (237, 66, 69, 255)

RED_BRIGHT = (255, 118, 120, 255)   # hellere Variante, wenn du redest

# Sehr sanftes, langsames Pulsieren (Periode in Sekunden) ueber Transparenz
PULSE_PERIOD = 5.0
PULSE_MIN, PULSE_MAX = 0.78, 0.86
PULSE_MS = 70                       # Update-Intervall des Overlays
SOUND_VOLUME = 0.09                 # Lautstaerke der Mute-Toene (0..1), bewusst leise


def load_settings():
    try:
        with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("hotkey"), list) and data["hotkey"]:
            return data
    except Exception:
        pass
    return {"hotkey": DEFAULT_HOTKEY}


def save_settings(data):
    os.makedirs(SETTINGS_DIR, exist_ok=True)
    with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


# ---------------------------------------------------------------- Mikrofone (ALLE Aufnahmegeraete)
def capture_volumes():
    vols = []
    try:
        enumerator = AudioUtilities.GetDeviceEnumerator()
        coll = enumerator.EnumAudioEndpoints(1, 1)   # 1 = Aufnahme, 1 = nur aktive Geraete
        for i in range(coll.GetCount()):
            try:
                dev = coll.Item(i)
                iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
                vols.append(cast(iface, POINTER(IAudioEndpointVolume)))
            except Exception:
                pass
    except Exception as e:
        print("Geraete-Fehler:", e)
    return vols


def is_muted():
    try:
        vols = capture_volumes()
        return bool(vols) and all(v.GetMute() for v in vols)
    except Exception:
        return False


def set_muted(state):
    for v in capture_volumes():
        try:
            v.SetMute(1 if state else 0, None)
        except Exception as e:
            print("Mute-Fehler:", e)


# ---------------------------------------------------------------- Pegel (Mikro-Aktivitaet, auch wenn gemutet)
def capture_meters():
    meters = []
    if IAudioMeterInformation is None:
        return meters
    try:
        enumerator = AudioUtilities.GetDeviceEnumerator()
        coll = enumerator.EnumAudioEndpoints(1, 1)
        for i in range(coll.GetCount()):
            try:
                dev = coll.Item(i)
                iface = dev.Activate(IAudioMeterInformation._iid_, CLSCTX_ALL, None)
                meters.append(cast(iface, POINTER(IAudioMeterInformation)))
            except Exception:
                pass
    except Exception as e:
        print("Pegel-Fehler:", e)
    return meters


# ---------------------------------------------------------------- Sounds (leise, weich, selbst erzeugt)
def make_tone_wav(freqs, note_ms=120, volume=SOUND_VOLUME, rate=44100):
    frames = bytearray()
    for f in freqs:
        n = int(rate * note_ms / 1000)
        for i in range(n):
            env = math.sin(math.pi * i / n) ** 2          # weiches Ein-/Ausblenden
            v = volume * env * math.sin(2 * math.pi * f * i / rate)
            frames += struct.pack("<h", int(v * 32767))
    frames += b"\x00\x00" * int(rate * 0.03)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return buf.getvalue()


def _sound_file(name, freqs):
    path = os.path.join(SETTINGS_DIR, name)
    try:
        os.makedirs(SETTINGS_DIR, exist_ok=True)
        with open(path, "wb") as f:                 # immer neu schreiben (Lautstaerke-Aenderungen)
            f.write(make_tone_wav(freqs))
    except Exception as e:
        print("Sound-Datei-Fehler:", e)
    return path


SOUND_MUTE = _sound_file("mute.wav", [523.25, 392.00])       # fallend
SOUND_UNMUTE = _sound_file("unmute.wav", [392.00, 523.25])   # steigend


def play_sound(path):
    # winsound kann Speicher-WAVs nicht asynchron abspielen -> Datei + SND_ASYNC
    try:
        winsound.PlaySound(path, winsound.SND_FILENAME | winsound.SND_ASYNC)
    except Exception as e:
        print("Sound-Fehler:", e)


# ---------------------------------------------------------------- Icon zeichnen (echtes Alpha, kein Rand)
def draw_mic_big(size=1024, color=RED):
    k = size / 512
    # Hintergrund: gleiche Farbe, aber Alpha 0 -> beim Skalieren kein dunkler/farbiger Rand
    img = Image.new("RGBA", (size, size), color[:3] + (0,))
    d = ImageDraw.Draw(img)

    def S(v):
        return v * k

    def rline(draw, p1, p2, w, fill):
        draw.line([(S(p1[0]), S(p1[1])), (S(p2[0]), S(p2[1]))], fill=fill, width=int(S(w)))
        r = S(w) / 2
        for x, y in (p1, p2):
            draw.ellipse([S(x) - r, S(y) - r, S(x) + r, S(y) + r], fill=fill)

    # Mikro-Kapsel
    d.rounded_rectangle([S(190), S(50), S(322), S(284)], radius=S(66), fill=color)

    # Halterung (U-Bogen mit runden Enden)
    d.arc([S(140), S(140), S(372), S(372)], 0, 180, fill=color, width=int(S(28)))
    for x in (154, 358):
        r = S(14)
        d.ellipse([S(x) - r, S(256) - r, S(x) + r, S(256) + r], fill=color)

    # Stiel und Fuss
    rline(d, (256, 358), (256, 425), 28, color)
    rline(d, (194, 432), (318, 432), 28, color)

    # Weiche, transparente Luecke um den Schraegstrich (wie bei Discord)
    gap = Image.new("L", (size, size), 0)
    rline(ImageDraw.Draw(gap), (96, 70), (416, 450), 84, 255)
    img.putalpha(ImageChops.subtract(img.getchannel("A"), gap))

    # Schraegstrich mit runden Enden
    rline(ImageDraw.Draw(img), (96, 70), (416, 450), 34, color)
    return img


def make_overlay_bgra(color=RED):
    # Hochskaliert zeichnen, runterskalieren = glatte Kanten; dann premultiplied BGRA
    img = draw_mic_big(color=color).resize((ICON_SIZE, ICON_SIZE), Image.LANCZOS)
    a = img.getchannel("A")
    rgb = Image.new("RGB", img.size, (0, 0, 0))
    rgb.paste(img.convert("RGB"), mask=a)      # premultiplied
    r, g, b = rgb.split()
    return Image.merge("RGBA", (b, g, r, a)).tobytes()


def make_tray_image():
    return draw_mic_big().resize((64, 64), Image.LANCZOS)


# ---------------------------------------------------------------- Layered Window (per-Pixel-Alpha)
class BITMAPINFOHEADER(Structure):
    _fields_ = [("biSize", ctypes.c_uint32), ("biWidth", c_long), ("biHeight", c_long),
                ("biPlanes", ctypes.c_uint16), ("biBitCount", ctypes.c_uint16),
                ("biCompression", ctypes.c_uint32), ("biSizeImage", ctypes.c_uint32),
                ("biXPelsPerMeter", c_long), ("biYPelsPerMeter", c_long),
                ("biClrUsed", ctypes.c_uint32), ("biClrImportant", ctypes.c_uint32)]


class BLENDFUNCTION(Structure):
    _fields_ = [("BlendOp", c_ubyte), ("BlendFlags", c_ubyte),
                ("SourceConstantAlpha", c_ubyte), ("AlphaFormat", c_ubyte)]


class POINT(Structure):
    _fields_ = [("x", c_long), ("y", c_long)]


class SIZE(Structure):
    _fields_ = [("cx", c_long), ("cy", c_long)]


class WNDCLASSW(Structure):
    _fields_ = [("style", c_uint), ("lpfnWndProc", c_void_p), ("cbClsExtra", c_int),
                ("cbWndExtra", c_int), ("hInstance", c_void_p), ("hIcon", c_void_p),
                ("hCursor", c_void_p), ("hbrBackground", c_void_p),
                ("lpszMenuName", ctypes.c_wchar_p), ("lpszClassName", ctypes.c_wchar_p)]


user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
kernel32.GetModuleHandleW.restype = c_void_p
kernel32.GetModuleHandleW.argtypes = [c_void_p]
user32.CreateWindowExW.restype = c_void_p
user32.CreateWindowExW.argtypes = [ctypes.c_uint32, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint32,
                                   c_int, c_int, c_int, c_int, c_void_p, c_void_p, c_void_p, c_void_p]
user32.RegisterClassW.argtypes = [c_void_p]
user32.ShowWindow.argtypes = [c_void_p, c_int]
user32.DestroyWindow.argtypes = [c_void_p]
user32.SetWindowPos.argtypes = [c_void_p, c_void_p, c_int, c_int, c_int, c_int, c_uint]
user32.DefWindowProcW.restype = c_void_p
gdi32 = ctypes.windll.gdi32
user32.GetDC.restype = c_void_p
user32.GetDC.argtypes = [c_void_p]
user32.GetParent.restype = c_void_p
user32.GetParent.argtypes = [c_void_p]
user32.UpdateLayeredWindow.argtypes = [c_void_p, c_void_p, c_void_p, c_void_p, c_void_p,
                                       c_void_p, ctypes.c_uint32, c_void_p, ctypes.c_uint32]
gdi32.CreateCompatibleDC.restype = c_void_p
gdi32.CreateCompatibleDC.argtypes = [c_void_p]
gdi32.CreateDIBSection.restype = c_void_p
gdi32.CreateDIBSection.argtypes = [c_void_p, c_void_p, c_uint, c_void_p, c_void_p, ctypes.c_uint32]
gdi32.SelectObject.restype = c_void_p
gdi32.SelectObject.argtypes = [c_void_p, c_void_p]


# ---------------------------------------------------------------- Input-Namen
MOD_MAP = {
    "ctrl_l": "ctrl", "ctrl_r": "ctrl", "alt_l": "alt", "alt_r": "alt", "alt_gr": "alt",
    "shift_l": "shift", "shift_r": "shift", "cmd_l": "cmd", "cmd_r": "cmd",
}


def norm_key(key):
    if isinstance(key, keyboard.Key):
        return MOD_MAP.get(key.name, key.name)
    vk = getattr(key, "vk", None)
    if vk is not None:
        return f"vk:{vk}"
    return f"char:{getattr(key, 'char', '?')}"


def pretty(name):
    if name.startswith("vk:"):
        v = int(name[3:])
        if 48 <= v <= 90:
            return chr(v)
        if 112 <= v <= 135:
            return f"F{v - 111}"
        return f"Taste {v}"
    if name.startswith("mouse:"):
        return {"left": "Linksklick", "right": "Rechtsklick", "middle": "Mausrad-Klick",
                "x1": "Maus Zurück-Taste", "x2": "Maus Vor-Taste"}.get(name[6:], "Maus " + name[6:])
    return name.capitalize()


def pretty_combo(combo):
    return " + ".join(pretty(k) for k in combo)


# ---------------------------------------------------------------- App
class App:
    def __init__(self):
        self.settings = load_settings()
        self.hotkey = set(self.settings["hotkey"])
        self.q = queue.Queue()
        self.pressed = set()
        self.fired = False
        self.capturing = False
        self.captured = []
        self.dialog = None
        self.anim_job = None
        self.phase = 0
        self.top_counter = 0
        self.t0 = time.time()
        self.level = 0.0
        self.bright = False
        self.meters = []

        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(2)
        except Exception:
            pass

        self.root = tk.Tk()
        self.root.withdraw()                       # Tk-Fenster bleibt unsichtbar (nur fuer Dialog/Mainloop)
        self.hwnd = None
        self.create_overlay_window()
        self.init_bitmap()

        self.muted = is_muted()
        self.meters = capture_meters()
        self.apply_visibility()

        # Listener (nur Tasten + Mausklicks, KEINE Mausbewegung -> kaum Last)
        keyboard.Listener(on_press=self.on_key_press, on_release=self.on_key_release, daemon=True).start()
        mouse.Listener(on_click=self.on_click, daemon=True).start()

        # Tray (nur Rechtsklick-Menue)
        self.tray = pystray.Icon(
            "quickHotkeys", make_tray_image(), "quickHotkeys",
            menu=pystray.Menu(
                pystray.MenuItem(lambda item: f"Hotkey: {pretty_combo(self.settings['hotkey'])}",
                                 None, enabled=False),
                pystray.MenuItem("Hotkey ändern", lambda: self.q.put(("change",))),
                pystray.MenuItem("Beenden", lambda: self.q.put(("quit",))),
            ),
        )
        self.tray.run_detached()

        self.root.after(100, self.poll)
        self.root.after(2000, self.sync_state)

    # --- Eigenes natives, durchklickbares Layered-Window (per-Pixel-Alpha)
    def create_overlay_window(self):
        WS_POPUP = 0x80000000
        WS_EX_TRANSPARENT, WS_EX_LAYERED = 0x20, 0x80000
        WS_EX_TOOLWINDOW, WS_EX_NOACTIVATE, WS_EX_TOPMOST = 0x80, 0x8000000, 0x8
        hinst = kernel32.GetModuleHandleW(None)
        wc = WNDCLASSW()
        wc.lpfnWndProc = ctypes.cast(user32.DefWindowProcW, c_void_p).value
        wc.hInstance = hinst
        wc.lpszClassName = "quickHotkeysOverlay"
        user32.RegisterClassW(byref(wc))
        self.hwnd = user32.CreateWindowExW(
            WS_EX_TRANSPARENT | WS_EX_LAYERED | WS_EX_TOOLWINDOW | WS_EX_NOACTIVATE | WS_EX_TOPMOST,
            "quickHotkeysOverlay", "quickHotkeysOverlay", WS_POPUP,
            0, 0, ICON_SIZE, ICON_SIZE, None, None, hinst, None)

    def bring_to_front(self):
        # Position oben rechts explizit setzen + ganz nach vorne (HWND_TOPMOST, NOACTIVATE)
        sw = user32.GetSystemMetrics(0)
        x = sw - ICON_SIZE - MARGIN
        user32.SetWindowPos(self.hwnd, c_void_p(-1), x, MARGIN, ICON_SIZE, ICON_SIZE, 0x10 | 0x40)

    # --- Zwei Bitmaps (normal + hell) einmalig vorbereiten
    def init_bitmap(self):
        bmi = BITMAPINFOHEADER()
        bmi.biSize = ctypes.sizeof(BITMAPINFOHEADER)
        bmi.biWidth = ICON_SIZE
        bmi.biHeight = -ICON_SIZE        # top-down
        bmi.biPlanes = 1
        bmi.biBitCount = 32
        bmi.biCompression = 0
        screen_dc = user32.GetDC(None)
        self.memdc = gdi32.CreateCompatibleDC(screen_dc)
        self.hbmps = []
        for color in (RED, RED_BRIGHT):
            data = make_overlay_bgra(color)
            bits = c_void_p()
            hbmp = gdi32.CreateDIBSection(screen_dc, byref(bmi), 0, byref(bits), None, 0)
            ctypes.memmove(bits, data, len(data))
            self.hbmps.append(hbmp)
        gdi32.SelectObject(self.memdc, self.hbmps[0])

    def update_overlay(self, alpha):
        # Position wird NICHT hier gesetzt (pptDst=None), sondern in bring_to_front()
        size = SIZE(ICON_SIZE, ICON_SIZE)
        src = POINT(0, 0)
        blend = BLENDFUNCTION(0, 0, alpha, 1)           # AC_SRC_OVER, AC_SRC_ALPHA
        ok = user32.UpdateLayeredWindow(self.hwnd, None, None, byref(size),
                                        self.memdc, byref(src), 0, byref(blend), 2)
        if not ok:
            print("UpdateLayeredWindow-Fehler:", ctypes.GetLastError())

    # --- Hotkey-Erkennung
    def handle_input(self, name, down):
        if self.capturing:
            if down:
                if name not in self.captured:
                    self.captured.append(name)
            elif self.captured:
                combo, self.captured, self.capturing = self.captured, [], False
                self.q.put(("captured", combo))
            return
        # Andere gedrueckte Tasten (z. B. WASD) stoeren nicht: es reicht, dass ALLE Hotkey-Tasten gedrueckt sind
        if down:
            self.pressed.add(name)
        else:
            self.pressed.discard(name)
        active = self.hotkey <= self.pressed
        if active and not self.fired:
            self.fired = True
            self.q.put(("toggle",))
        elif not active:
            self.fired = False

    def on_key_press(self, key):
        self.handle_input(norm_key(key), True)

    def on_key_release(self, key):
        self.handle_input(norm_key(key), False)

    def on_click(self, x, y, button, pressed):
        self.handle_input(f"mouse:{button.name}", pressed)

    # --- Hauptschleife (GUI/COM im Main-Thread)
    def poll(self):
        try:
            while True:
                msg = self.q.get_nowait()
                if msg[0] == "toggle":
                    self.muted = not self.muted
                    set_muted(self.muted)
                    play_sound(SOUND_MUTE if self.muted else SOUND_UNMUTE)
                    self.apply_visibility()
                elif msg[0] == "change":
                    self.open_dialog()
                elif msg[0] == "captured":
                    self.settings["hotkey"] = msg[1]
                    self.hotkey = set(msg[1])
                    self.pressed.clear()
                    save_settings(self.settings)
                    self.close_dialog()
                    self.tray.update_menu()
                elif msg[0] == "quit":
                    self.quit()
                    return
        except queue.Empty:
            pass
        self.root.after(100, self.poll)

    def open_dialog(self):
        if self.dialog:
            return
        d = tk.Toplevel(self.root)
        d.title("Hotkey ändern")
        d.attributes("-topmost", True)
        d.geometry("340x120")
        d.resizable(False, False)
        tk.Label(d, text="Drücke jetzt die neue Taste, Kombination\noder Maustaste …",
                 font=("Segoe UI", 11), pady=14).pack()
        tk.Button(d, text="Abbrechen", command=self.close_dialog).pack()
        d.protocol("WM_DELETE_WINDOW", self.close_dialog)
        self.dialog = d
        self.captured = []
        self.pressed.clear()
        self.capturing = True

    def close_dialog(self):
        self.capturing = False
        self.captured = []
        if self.dialog:
            self.dialog.destroy()
            self.dialog = None

    # --- Overlay: nur sichtbar + animiert, wenn gemutet
    def apply_visibility(self):
        if self.muted:
            self.level = 0.0
            self.bright = False
            gdi32.SelectObject(self.memdc, self.hbmps[0])
            self.bring_to_front()
            user32.ShowWindow(self.hwnd, 4)       # SW_SHOWNOACTIVATE
            self.update_overlay(int(PULSE_MAX * 255))
            if self.anim_job is None:
                self.animate()
        else:
            if self.anim_job is not None:
                self.root.after_cancel(self.anim_job)
                self.anim_job = None
            user32.ShowWindow(self.hwnd, 0)   # SW_HIDE -> Windows muss nichts zeichnen

    def read_peak(self):
        peak = 0.0
        for m in self.meters:
            try:
                peak = max(peak, m.GetPeakValue())
            except Exception:
                pass
        return peak

    def animate(self):
        t = time.time() - self.t0
        pulse = PULSE_MIN + (PULSE_MAX - PULSE_MIN) * (0.5 + 0.5 * math.sin(2 * math.pi * t / PULSE_PERIOD))

        # Sprach-Aktivitaet: weich hoch, langsam runter
        target = min(1.0, self.read_peak() * 5.0)
        self.level += (target - self.level) * (0.4 if target > self.level else 0.1)
        bright = self.level > (0.2 if self.bright else 0.35)
        if bright != self.bright:
            self.bright = bright
            gdi32.SelectObject(self.memdc, self.hbmps[1 if bright else 0])

        alpha = pulse + (1.0 - pulse) * min(1.0, self.level * 1.5)
        self.update_overlay(int(alpha * 255))

        self.top_counter += 1
        if self.top_counter >= 3:           # ca. alle 0,2 s nach vorne holen (Vollbild)
            self.top_counter = 0
            self.bring_to_front()
        self.anim_job = self.root.after(PULSE_MS, self.animate)

    def sync_state(self):
        self.meters = capture_meters()
        if self.muted:
            # Mute durchsetzen, auch fuer neu eingesteckte Mikrofone
            set_muted(True)
        else:
            # falls alle Mikros woanders (z. B. in Windows) gemutet wurden
            if is_muted():
                self.muted = True
                self.apply_visibility()
        self.root.after(2000, self.sync_state)

    def quit(self):
        if self.muted:
            set_muted(False)   # beim Beenden alle Mikros wieder freigeben
        try:
            self.tray.stop()
        except Exception:
            pass
        try:
            user32.DestroyWindow(self.hwnd)
        except Exception:
            pass
        self.root.destroy()

    def run(self):
        self.root.mainloop()


if __name__ == "__main__":
    # nur eine Instanz erlauben
    mutex = ctypes.windll.kernel32.CreateMutexW(None, False, "quickHotkeys_mic_mutex")
    if ctypes.windll.kernel32.GetLastError() == 183:  # ERROR_ALREADY_EXISTS
        sys.exit(0)
    # niedrige Prozess-Prioritaet (BELOW_NORMAL)
    try:
        ctypes.windll.kernel32.SetPriorityClass(ctypes.windll.kernel32.GetCurrentProcess(), 0x00004000)
    except Exception:
        pass
    App().run()
