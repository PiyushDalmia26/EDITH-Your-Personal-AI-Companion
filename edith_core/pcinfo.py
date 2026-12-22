"""The laptop itself: battery, a quick status report, screen brightness, and low-battery warnings.

Brightness uses Windows' own brightness control for built-in laptop screens (WMI), through one fixed
PowerShell command with a number EDITH checks first. External monitors usually don't support it.
"""
import os
import re
import shutil
import subprocess
import sys
import threading
import time

from . import storage

WINDOWS = sys.platform == "win32"
DRY_RUN = bool(os.environ.get("EDITH_DRY_ACTIONS")) or not WINDOWS
FAKE_BATTERY = os.environ.get("EDITH_FAKE_BATTERY")  # tests: "64,1" = 64% and plugged in
LAST_DRY = []


def _say(en, hi, text):
    from .smart import say
    return say(en, hi, text)


# ----------------------------------------------------------------------------- battery

def battery():
    """{"percent", "plugged", "secs_left"} or None when there's no battery (desktop PC)."""
    if FAKE_BATTERY:
        pct, plugged = FAKE_BATTERY.split(",")
        return {"percent": int(pct), "plugged": plugged == "1", "secs_left": None if plugged == "1" else 5400}
    try:
        import psutil
        b = psutil.sensors_battery()
    except Exception:
        return None
    if b is None:
        return None
    left = b.secsleft if isinstance(b.secsleft, int) and b.secsleft > 0 else None
    return {"percent": round(b.percent), "plugged": bool(b.power_plugged), "secs_left": left}


def _span(secs):
    h, m = divmod(int(secs) // 60, 60)
    if h and m:
        return f"{h} h {m} min"
    return f"{h} h" if h else f"{m} min"


def battery_text(text=""):
    b = battery()
    if not b:
        return _say("This PC doesn't report a battery, so it's probably plugged in all the time.",
                    "Is PC mein battery nahi dikh rahi, shayad yeh hamesha plug mein rehta hai.", text)
    pct = b["percent"]
    if b["plugged"]:
        if pct >= 100:
            return _say("Battery is full (100%) and plugged in.", "Battery full hai (100%) aur charger laga hai.", text)
        return _say(f"Battery is at {pct}% and charging.", f"Battery {pct}% hai aur charge ho rahi hai.", text)
    left = f", about {_span(b['secs_left'])} left" if b["secs_left"] else ""
    left_hi = f", lagbhag {_span(b['secs_left'])} aur chalegi" if b["secs_left"] else ""
    warn = " Plug in soon." if pct <= 20 else ""
    warn_hi = " Jaldi charger laga lo." if pct <= 20 else ""
    return _say(f"Battery is at {pct}%, on battery power{left}.{warn}", f"Battery {pct}% hai, charger nahi laga{left_hi}.{warn_hi}", text)


# ----------------------------------------------------------------------------- status report

def _system_drive():
    return os.environ.get("SystemDrive", "C:") + "\\" if WINDOWS else "/"


def status_report(text="", settings=None):
    settings = settings or storage.load_settings()
    parts, flags = [], []
    try:
        import psutil
        cpu = round(psutil.cpu_percent(interval=0.4))
        vm = psutil.virtual_memory()
        ram, total = round(vm.percent), vm.total / 1e9
        parts.append(f"CPU {cpu}%")
        parts.append(f"memory {ram}% of {total:.0f} GB")
        if cpu >= 85:
            flags.append("the CPU is working hard right now")
        if ram >= 90:
            flags.append("memory is nearly full, so closing a few apps or Chrome tabs will help")
        up = time.time() - psutil.boot_time()
        uptime = _span(up) if up < 86400 * 3 else f"{int(up // 86400)} days"
    except Exception:
        uptime = ""
    try:
        du = shutil.disk_usage(_system_drive())
        free = du.free / 1e9
        drive = _system_drive().rstrip("\\")
        parts.append(f"{free:.0f} GB free on {drive}")
        if free < 5:
            flags.append(f"{drive} is almost full ({free:.1f} GB left), which can slow Windows down")
    except OSError:
        pass
    b = battery()
    if b:
        parts.append(f"battery {b['percent']}%" + (" and charging" if b["plugged"] and b["percent"] < 100 else
                                                    " (plugged in)" if b["plugged"] else ""))
        if not b["plugged"] and b["percent"] <= 20:
            flags.append("the battery is low")
    brains = []
    try:
        from . import providers
        providers.ollama_version()
        model = settings.get("models", {}).get("ollama") or ""
        if model == "auto":
            model = "Auto picks the model for each job"
        brains.append(f"local brain online{f' ({model})' if model else ''}")
    except Exception:
        brains.append("local brain offline (Ollama isn't running)")
        flags.append("my local brain is offline")
    backup = storage.pick_backup(settings)
    if backup:
        from . import providers
        brains.append(f"{providers.LABELS.get(backup, backup)} on standby")
    head = "All systems normal." if not flags else "Mostly fine, but " + "; ".join(flags) + "."
    line = f"{head} {', '.join(parts)}." if parts else head
    line = line[0].upper() + line[1:]
    tail = f" {brains[0][0].upper() + brains[0][1:]}" + (f", {brains[1]}" if len(brains) > 1 else "") + "."
    if uptime:
        tail += f" Up for {uptime}."
    return line + tail


# ----------------------------------------------------------------------------- brightness

_PS_BRIGHT = (
    "$ErrorActionPreference='Stop';"
    "$cur=(Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightness | Select-Object -First 1).CurrentBrightness;"
    "$new={NEW};"
    "if($new -lt 0){{$new=[int]$cur+({DELTA})}};"
    "if($new -lt 5){{$new=5}};if($new -gt 100){{$new=100}};"
    "$m=Get-WmiObject -Namespace root/WMI -Class WmiMonitorBrightnessMethods | Select-Object -First 1;"
    "[void]$m.WmiSetBrightness(1,[byte]$new);"
    "Write-Output $new"
)


def set_brightness(level=None, delta=0):
    """Set the laptop screen to `level` (5-100) or move it by `delta`. Returns the new level."""
    if level is not None:
        level = max(5, min(100, int(level)))
    delta = max(-100, min(100, int(delta)))
    if DRY_RUN:
        LAST_DRY.append(("brightness", level, delta))
        del LAST_DRY[:-20]
        return level if level is not None else max(5, min(100, 50 + delta))
    script = _PS_BRIGHT.format(NEW=level if level is not None else -1, DELTA=delta)
    out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                         capture_output=True, text=True, timeout=12, creationflags=0x08000000)
    m = re.search(r"(\d+)\s*$", out.stdout or "")
    if out.returncode != 0 or not m:
        raise RuntimeError("no brightness control")
    return int(m.group(1))


def brightness(cmd, text=""):
    op = cmd.target
    try:
        if op == "set":
            new = set_brightness(level=cmd.extra["level"])
        else:
            new = set_brightness(delta={"up": 20, "down": -20, "max": 100, "min": -100}[op])
    except Exception:
        return False, _say("I can't change this screen's brightness. It works on built-in laptop screens; for a "
                           "monitor, use its own buttons.", "Is screen ki brightness main nahi badal paa rahi. Yeh laptop "
                           "ki apni screen par chalta hai; monitor ke liye uske buttons use karo.", text)
    storage.log_activity("action", f"Set screen brightness to {new}%.")
    return True, _say(f"Brightness set to {new}%.", f"Brightness {new}% kar di.", text)


# ----------------------------------------------------------------------------- low-battery warnings

_monitor = {"thread": None, "warned": set()}


def _check_battery_once(fire):
    b = battery()
    if not b:
        return
    if b["plugged"]:
        _monitor["warned"].clear()
        return
    if not storage.load_settings().get("battery_alerts", True):
        return
    pct = b["percent"]
    for level, text in ((10, f"Battery at {pct}%. Plug me in now, or I'll go dark soon."),
                        (20, f"Battery at {pct}%. Time to find the charger.")):
        if pct <= level and level not in _monitor["warned"]:
            _monitor["warned"].update({lv for lv in (10, 20) if lv >= level})
            fire(text)
            return


def start_monitor(fire, every=60):
    """Warn once at 20% and once at 10% while on battery (resets when the charger goes in)."""
    if _monitor["thread"] is not None:
        return

    def loop():
        while True:
            try:
                _check_battery_once(fire)
            except Exception as e:
                print("battery monitor:", e, flush=True)
            time.sleep(every)

    _monitor["thread"] = threading.Thread(target=loop, daemon=True, name="edith-battery")
    _monitor["thread"].start()


# ----------------------------------------------------------------------------- understanding requests

_BATTERY = re.compile(
    r"^(?:battery|battery status|battery level|battery percentage|battery percent|battery life|battery health|battery left)$"
    r"|^(?:how much|kitni|kitna)\s+battery(?:\s+(?:is left|left|do i have|is there|hai|bachi hai|bacha hai|bachi|baaki hai|h))?$"
    r"|^(?:what'?s|what is|whats|check|show|tell me)\s+(?:me\s+)?(?:my\s+|the\s+)?(?:laptop'?s?\s+)?battery(?:\s+(?:level|status|percentage|life|percent))?$"
    r"|^(?:(?:mera|meri|laptop ki|pc ki)\s+)?battery\s+(?:kitni|kitna|kya|ka status)\s*(?:hai|h|bachi hai|bacha hai|bachi|percent hai|baaki hai)?(?:\s+abhi)?$"
    r"|^battery\s+(?:check karo|check kar do|batao|bata do|dikhao|status batao)$"
    r"|^(?:is\s+(?:my\s+|the\s+)?(?:laptop|pc|computer|it|battery)\s+charging|am i charging|is the charger (?:on|connected|plugged in))$"
    r"|^(?:laptop\s+)?charging (?:ho raha hai|ho rahi hai|ho rha hai)(?: kya)?$|^(?:laptop\s+)?charge\s+(?:kitna|kitni)\s+(?:hai|hua|bacha|bachi)(?: hai)?$"
    r"|^charger (?:laga hai|connected hai)(?: kya)?$")
_STATUS = re.compile(
    r"^(?:status report|system status|system report|system check|run (?:a\s+)?(?:system\s+)?(?:check|diagnostics?|scan)|diagnostics?|"
    r"full status|status|health check|pc status|laptop status|status update|all systems(?: ok| go| good)?|"
    r"how'?s my (?:laptop|pc|computer|system)(?: doing)?|how is my (?:laptop|pc|computer|system)(?: doing)?|"
    r"how are (?:my|the) systems|(?:laptop|pc|system|computer) (?:ka|ki) (?:haal|status|health|halat)(?: kya hai| kaisa hai| batao| bata do)?|"
    r"(?:laptop|pc|system|computer) kaisa chal raha hai|sab (?:theek|thik) (?:chal raha hai|hai)(?: kya)?|system ka status(?: batao)?)$")
_BRIGHT_UP = re.compile(
    r"^(?:increase|raise|turn up|boost|up|bump up|crank up)\s+(?:the\s+|my\s+)?(?:screen\s+)?brightness(?:\s+(?:a bit|a little|thoda|more))?$"
    r"|^(?:screen\s+)?brightness\s+(?:up|badhao|badha do|tez karo|tez kar do|zyada karo|zyada kar do|increase|increase karo|high karo|"
    r"thoda badhao|aur badhao|upar karo|more)$"
    r"|^(?:make\s+)?(?:the\s+)?screen\s+(?:brighter|bright karo|bright kar do|tez karo)$|^brighter(?: screen)?$"
    r"|^(?:it'?s|its|the screen is|screen is)\s+(?:too\s+)?(?:dark|dim)$|^screen\s+(?:bahut\s+)?(?:dark|dim)\s+(?:hai|h|he)$"
    r"|^screen ki roshni (?:badhao|badha do|tez karo)$")
_BRIGHT_DOWN = re.compile(
    r"^(?:decrease|lower|reduce|turn down|drop|down|bring down)\s+(?:the\s+|my\s+)?(?:screen\s+)?brightness(?:\s+(?:a bit|a little|thoda))?$"
    r"|^(?:screen\s+)?brightness\s+(?:down|kam karo|kam kar do|kam|ghatao|ghata do|kam kardo|low karo|low kar do|decrease|neeche karo|thoda kam karo|less)$"
    r"|^(?:dim|darken)\s+(?:the\s+|my\s+)?screen(?:\s+(?:a bit|a little))?$|^(?:make\s+)?(?:the\s+)?screen\s+(?:darker|dimmer|dim karo|dim kar do)$"
    r"|^screen\s+(?:dim|halki|dark)\s+(?:karo|kar do)$|^(?:it'?s|its|the screen is|screen is)\s+(?:too|so|very)\s+bright$"
    r"|^screen\s+(?:bahut\s+)?(?:bright|tez)\s+(?:hai|h|he)$|^(?:too bright|aankhon mein chubh rahi hai)$|^screen ki roshni (?:kam karo|kam kar do)$")
_BRIGHT_SET = re.compile(
    r"^(?:set\s+|put\s+|change\s+)?(?:the\s+|my\s+)?(?:screen\s+)?brightness\s+(?:to\s+|at\s+|on\s+)?(\d{1,3})\s*(?:%|percent)?"
    r"(?:\s+(?:karo|kar do|pe karo|par karo|pe kar do|pe|par))?$"
    r"|^(?:screen\s+)?brightness\s+(\d{1,3})\s*(?:%|percent)?\s+(?:karo|kar do|pe karo|par karo|pe|par|rakho|set karo)$")
_BRIGHT_MAX = re.compile(r"^(?:full|max|maximum)\s+brightness$|^(?:screen\s+)?brightness\s+(?:full|max|maximum|to max|to full|full karo|full kar do|max karo|100)$")
_BRIGHT_MIN = re.compile(r"^(?:lowest|minimum|min)\s+brightness$|^(?:screen\s+)?brightness\s+(?:lowest|minimum|to minimum|sabse kam|ekdum kam)(?:\s+(?:karo|kar do))?$")


def detect(low):
    from .actions import Command
    if not low:
        return None
    if _BATTERY.match(low):
        return Command("battery")
    if _STATUS.match(low):
        return Command("status")
    m = _BRIGHT_SET.match(low)
    if m:
        return Command("brightness", "set", {"level": int(m.group(1) or m.group(2))})
    if _BRIGHT_MAX.match(low):
        return Command("brightness", "max")
    if _BRIGHT_MIN.match(low):
        return Command("brightness", "min")
    if _BRIGHT_UP.match(low):
        return Command("brightness", "up")
    if _BRIGHT_DOWN.match(low):
        return Command("brightness", "down")
    return None
