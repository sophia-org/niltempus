"""Virtual keyboard and mouse for an agent-driven native test session (t018).

Every event first checks that the test VT is in the foreground. When it is not,
held keys are released and the device closes, so input cannot follow a VT
switch into another login. Backspace is never registered, so the emergency
chord cannot be sent. The device reports the virtual bus: a session records it
as virtual, never as physical input.
"""

import fcntl
import os
from pathlib import Path
import time

import uinput_text_injector as uinput

BUS_VIRTUAL = 0x06
ACTIVE_VT = Path("/sys/class/tty/tty0/active")
KEYS = {
    **{name: code for name, code in uinput.KEY_CODES.items() if name != "\n"},
    "1": 2, "2": 3, "3": 4,
    "esc": 1, "tab": 15, "ret": 28, "ctrl": 29, "shift": 42, "alt": 56,
    "up": 103, "left": 105, "right": 106, "down": 108, "delete": 111, "super": 125,
    "f8": 66,  # the lock run leaves for tty8, which has no login prompt
}
BUTTONS = {"left": 0x110, "right": 0x111}


class WrongTerminal(RuntimeError):
    pass


class Desktop:
    def __init__(self, vt, descriptor=None, active=ACTIVE_VT, interval=0.02):
        self.vt, self.active, self.interval = vt, active, interval
        self.held = []
        self.fd = None
        self.check()
        self.fd = self.create() if descriptor is None else descriptor

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()

    def create(self):
        fd = os.open("/dev/uinput", os.O_WRONLY | os.O_NONBLOCK)
        try:
            for kind in (uinput.EV_SYN, uinput.EV_KEY, uinput.EV_REL):
                fcntl.ioctl(fd, uinput.UI_SET_EVBIT, kind)
            for axis in (uinput.REL_X, uinput.REL_Y):
                fcntl.ioctl(fd, uinput.UI_SET_RELBIT, axis)
            for code in (*KEYS.values(), *BUTTONS.values()):
                fcntl.ioctl(fd, uinput.UI_SET_KEYBIT, code)
            self.name = f"Sophia Virtual Desktop {os.getpid()}"
            fcntl.ioctl(fd, uinput.UI_DEV_SETUP, uinput.UINPUT_SETUP.pack(
                BUS_VIRTUAL, 0x534F, 0x5444, 1, self.name.encode().ljust(80, b"\0"), 0))
            fcntl.ioctl(fd, uinput.UI_DEV_CREATE)
            self.path = uinput.find_event_device(self.name, time.monotonic() + 5)
            return fd
        except BaseException:
            os.close(fd)
            raise

    def check(self):
        found = self.active.read_text().strip()
        if found != self.vt:
            self.close()
            raise WrongTerminal(f"{self.vt} is not in the foreground ({found} is)")

    def report(self, *events):
        for kind, code, value in events:
            uinput.emit(self.fd, kind, code, value)
        uinput.emit(self.fd, uinput.EV_SYN, uinput.SYN_REPORT, 0)

    def press(self, code):
        self.check()
        self.held.append(code)
        self.report((uinput.EV_KEY, code, 1))
        time.sleep(self.interval)

    def release(self, code):
        # A release is always safe to send, whichever VT is in front.
        self.held.remove(code)
        self.report((uinput.EV_KEY, code, 0))
        time.sleep(self.interval)

    def chord(self, *names):
        codes = [KEYS[name] for name in names]
        for code in codes:
            self.press(code)
        for code in reversed(codes):
            self.release(code)

    def move(self, dx, dy):
        self.check()
        self.report(*((uinput.EV_REL, axis, value) for axis, value in
                      ((uinput.REL_X, dx), (uinput.REL_Y, dy)) if value))
        time.sleep(self.interval)

    def click(self, button="left"):
        self.press(BUTTONS[button])
        self.release(BUTTONS[button])

    def drag(self, dx, dy, button="left", modifier=None, steps=10):
        """Hold an optional modifier and a button, move in steps, then let go."""
        held = [KEYS[modifier]] if modifier else []
        held.append(BUTTONS[button])
        for code in held:
            self.press(code)
        for step in range(steps):
            self.move(dx * (step + 1) // steps - dx * step // steps,
                      dy * (step + 1) // steps - dy * step // steps)
        for code in reversed(held):
            self.release(code)

    def close(self):
        if self.fd is None:
            return
        fd, self.fd = self.fd, None
        try:
            for code in reversed(self.held):
                uinput.emit(fd, uinput.EV_KEY, code, 0)
            uinput.emit(fd, uinput.EV_SYN, uinput.SYN_REPORT, 0)
        finally:
            self.held.clear()
            os.close(fd)  # the kernel destroys the device with its last descriptor
