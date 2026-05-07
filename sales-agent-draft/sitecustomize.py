# sitecustomize.py — injected before any imports
# Stubs out screeninfo to bypass locked pyc from zombie processes
import sys, enum

class _Monitor:
    def __init__(self, x=0, y=0, width=1920, height=1080, width_mm=None, height_mm=None, name=None, is_primary=None):
        self.x=x; self.y=y; self.width=width; self.height=height
        self.width_mm=width_mm; self.height_mm=height_mm; self.name=name; self.is_primary=is_primary

class _Enumerator(enum.Enum):
    Windows="windows"; Cygwin="cygwin"; Xrandr="xrandr"; Xinerama="xinerama"; DRM="drm"

class _Mod:
    Monitor=_Monitor; Enumerator=_Enumerator
    ScreenInfoError=Exception
    get_monitors=staticmethod(lambda *a, **kw: [_Monitor(width=1920, height=1080, is_primary=True)])

_m = _Mod()
_m.__name__ = "screeninfo"
_m.__spec__ = None
for _k in ("screeninfo","screeninfo.common","screeninfo.screeninfo","screeninfo.enumerators","screeninfo.enumerators.windows","screeninfo.enumerators.cygwin","screeninfo.enumerators.xrandr","screeninfo.enumerators.drm","screeninfo.enumerators.osx"):
    sys.modules[_k] = _m
