"""Runtime config — paths and Outlook/Graph availability checks."""
from __future__ import annotations
import json
import os

CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")

def _check_outlook() -> bool:
    """Return True only if pywin32 is installed AND Outlook COM server is reachable."""
    try:
        import win32com.client
        import pythoncom
        pythoncom.CoInitialize()
        try:
            win32com.client.Dispatch("Outlook.Application")
            return True
        except Exception:
            return False
        finally:
            try:
                pythoncom.CoUninitialize()
            except Exception:
                pass
    except ImportError:
        return False

OUTLOOK_AVAILABLE = _check_outlook()

# Graph is always available (pure HTTP, no OS dependency)
GRAPH_AVAILABLE = True


def load_config() -> dict:
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(data: dict) -> None:
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
