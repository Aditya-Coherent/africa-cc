"""Stub screeninfo — real package's common.pyc is file-locked by zombie processes."""
import enum

class Monitor:
    def __init__(self, x=0, y=0, width=1920, height=1080, width_mm=None, height_mm=None, name=None, is_primary=None):
        self.x, self.y, self.width, self.height = x, y, width, height
        self.width_mm, self.height_mm, self.name, self.is_primary = width_mm, height_mm, name, is_primary
    def __repr__(self):
        return f"Monitor(x={self.x}, y={self.y}, width={self.width}, height={self.height})"

class ScreenInfoError(Exception):
    pass

class Enumerator(enum.Enum):
    Windows = "windows"
    Cygwin = "cygwin"
    Xrandr = "xrandr"
    Xinerama = "xinerama"
    DRM = "drm"

def get_monitors(name=None):
    return [Monitor(x=0, y=0, width=1920, height=1080, is_primary=True, name="DISPLAY1")]
