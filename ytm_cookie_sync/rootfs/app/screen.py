"""Give the virtual display of the sign-in window a new size: screen.py WIDTH HEIGHT.

x11vnc follows a size change but refuses to make one, so noVNC cannot do it. Xvfb can take any size
up to the one it was started with. There is no window manager, so the browser window is resized too.
A process of its own: Xlib ends the whole process when the display goes away.
"""
import ctypes
import sys
import time

ULONG, UINT, INT, PTR = ctypes.c_ulong, ctypes.c_uint, ctypes.c_int, ctypes.c_void_p
WAIT = 15       # seconds for the browser window to appear
FULL = b"1280x900"
VIEWABLE = 2


class ModeInfo(ctypes.Structure):
    _fields_ = [("id", ULONG), ("width", UINT), ("height", UINT), ("dot_clock", ULONG),
                ("h_start", UINT), ("h_end", UINT), ("h_total", UINT), ("h_skew", UINT),
                ("v_start", UINT), ("v_end", UINT), ("v_total", UINT),
                ("name", ctypes.c_char_p), ("name_length", UINT), ("flags", ULONG)]


class Resources(ctypes.Structure):
    _fields_ = [("timestamp", ULONG), ("config_timestamp", ULONG), ("ncrtc", INT), ("crtcs", ctypes.POINTER(ULONG)),
                ("noutput", INT), ("outputs", ctypes.POINTER(ULONG)), ("nmode", INT), ("modes", ctypes.POINTER(ModeInfo))]


class Attributes(ctypes.Structure):
    _fields_ = [("x", INT), ("y", INT), ("width", INT), ("height", INT), ("border", INT), ("depth", INT),
                ("visual", PTR), ("root", ULONG), ("win_class", INT), ("bit_gravity", INT), ("win_gravity", INT),
                ("backing_store", INT), ("backing_planes", ULONG), ("backing_pixel", ULONG), ("save_under", INT),
                ("colormap", ULONG), ("map_installed", INT), ("map_state", INT), ("all_events", ctypes.c_long),
                ("your_events", ctypes.c_long), ("no_propagate", ctypes.c_long), ("override_redirect", INT),
                ("screen", PTR)]


class Display:
    def __init__(self) -> None:
        self.x, self.rr = ctypes.CDLL("libX11.so.6"), ctypes.CDLL("libXrandr.so.2")
        self.x.XOpenDisplay.restype = PTR
        self.x.XDefaultRootWindow.restype = ULONG
        self.x.XDefaultRootWindow.argtypes = [PTR]
        self.rr.XRRGetScreenResources.restype = ctypes.POINTER(Resources)
        self.rr.XRRCreateMode.restype = ULONG
        self.errors = 0
        self._handler = ctypes.CFUNCTYPE(INT, PTR, PTR)(self._on_error)
        self.x.XSetErrorHandler(self._handler)
        self.d = PTR(self.x.XOpenDisplay(None))
        if not self.d:
            sys.exit("no display")
        self.root = ULONG(self.x.XDefaultRootWindow(self.d))

    def _on_error(self, _display, _event) -> int:
        self.errors += 1
        return 0

    def windows(self) -> list[tuple[int, Attributes]]:
        """Visible windows of the browser, without menus and tooltips."""
        root, parent, count, children = ULONG(), ULONG(), UINT(), ctypes.POINTER(ULONG)()
        self.x.XQueryTree(self.d, self.root, ctypes.byref(root), ctypes.byref(parent),
                          ctypes.byref(children), ctypes.byref(count))
        found = []
        for i in range(count.value):
            a = Attributes()
            if (self.x.XGetWindowAttributes(self.d, ULONG(children[i]), ctypes.byref(a))
                    and a.map_state == VIEWABLE and not a.override_redirect):
                found.append((children[i], a))
        return found

    def size(self) -> tuple[int, int]:
        a = Attributes()
        self.x.XGetWindowAttributes(self.d, self.root, ctypes.byref(a))
        return a.width, a.height

    def set_size(self, width: int, height: int) -> None:
        res = self.rr.XRRGetScreenResources(self.d, self.root)
        r, name = res.contents, b"%dx%d" % (width, height)
        output, crtc = ULONG(r.outputs[0]), ULONG(r.crtcs[0])
        old = [(m.id, m.name) for m in r.modes[:r.nmode]]
        mode = next((i for i, n in old if n == name), None)
        if mode is None:
            info = ModeInfo(width=width, height=height, dot_clock=width * height * 60,
                            h_start=width, h_end=width, h_total=width, v_start=height, v_end=height, v_total=height,
                            name=name, name_length=len(name))
            mode = self.rr.XRRCreateMode(self.d, self.root, ctypes.byref(info))
            self.rr.XRRAddOutputMode(self.d, output, ULONG(mode))
        # Off, new size, on again; nobody may look in between.
        self.x.XGrabServer(self.d)
        self.rr.XRRSetCrtcConfig(self.d, res, crtc, ULONG(0), 0, 0, ULONG(0), ctypes.c_ushort(1), None, 0)
        self.rr.XRRSetScreenSize(self.d, self.root, width, height, round(width * 25.4 / 96), round(height * 25.4 / 96))
        self.rr.XRRSetCrtcConfig(self.d, res, crtc, ULONG(0), 0, 0, ULONG(mode), ctypes.c_ushort(1),
                                 ctypes.byref(output), 1)
        self.x.XUngrabServer(self.d)
        self.x.XSync(self.d, 0)
        failed = self.errors
        for i, n in old:        # one mode per size would pile up while a phone is turned
            if n not in (name, FULL):
                self.rr.XRRDeleteOutputMode(self.d, output, ULONG(i))
                self.rr.XRRDestroyMode(self.d, ULONG(i))
        self.x.XSync(self.d, 0)
        self.errors = failed


def main(width: int, height: int) -> int:
    display = Display()
    end = time.monotonic() + WAIT
    while not display.windows():
        if time.monotonic() > end:
            return 1
        time.sleep(0.2)
    if display.size() != (width, height):
        display.set_size(width, height)
    for window, a in display.windows():
        # The browser itself opens one pixel smaller than the display; leave that alone.
        if a.x or a.y or not (0 <= width - a.width <= 1 and 0 <= height - a.height <= 1):
            display.x.XMoveResizeWindow(display.d, ULONG(window), 0, 0, width, height)
    display.x.XSync(display.d, 0)
    return int(display.errors > 0 or display.size() != (width, height))


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]), int(sys.argv[2])))
