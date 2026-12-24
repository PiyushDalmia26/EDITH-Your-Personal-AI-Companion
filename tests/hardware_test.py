"""Hardware end to end through EDITH's chat: demo board, a fake Arduino on a virtual serial port (pty),
and a fake ESP board over HTTP with a key. Also settings validation and weather-vs-room-sensor wording."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import http.server, json, os, pty, re, threading, time, tty, urllib.parse, urllib.request

BASE = _URL
TOKEN = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(BASE + "/").read().decode()).group(1)
fails = []


def call(path, body=None, method=None, timeout=30):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"X-Edith-Token": TOKEN, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            t = r.read().decode()
            ct = r.headers["Content-Type"]
            return [json.loads(l) for l in t.splitlines() if l.strip()] if "ndjson" in ct else (json.loads(t) if "json" in ct else t)
    except urllib.error.HTTPError as e:
        return {"status": e.code, **json.loads(e.read())}


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {str(detail)[:400]}"))
    if not cond:
        fails.append(name)


def say(text):
    ev = call("/api/chat", dict(provider="auto", model="llama3.2:3b", messages=[{"role": "user", "content": text}]))
    route = next((e for e in ev if e["type"] == "route"), {})
    return route.get("provider"), "".join(e.get("text", "") for e in ev if e["type"] == "text")


# ---------------------------------------------------------------------- fake boards (same protocol as the sketch)
class FakeBoard:
    def __init__(self, name):
        self.name, self.lines, self.pins = name, [], {}

    def handle(self, line):
        self.lines.append(line)
        p = line.split()
        if not p:
            return "ERR empty"
        c = p[0].upper()
        if c == "PING":
            return f"OK EDITH {self.name}"
        if c in ("D", "P", "S"):
            if p[1] in ("0", "1"):
                return "ERR pin can't be used"
            self.pins[p[1]] = int(p[2])
            return "OK"
        if c == "DHT":
            return "VAL 27.4 58"
        if c == "T":
            return "VAL 26.0"
        if c == "US":
            return "VAL 42.3"
        if c == "A":
            return "VAL 300 1023"
        return "ERR unknown command"


def serial_board():
    """A fake Arduino on a pseudo-terminal: EDITH opens /dev/pts/N like a COM port."""
    master, slave = pty.openpty()
    tty.setraw(slave)
    board = FakeBoard("UNO")
    path = os.ttyname(slave)

    def run():
        buf = b""
        os.write(master, b"READY EDITH UNO\r\n")
        while True:
            try:
                data = os.read(master, 256)
            except OSError:
                return
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                os.write(master, (board.handle(line.decode().strip()) + "\r\n").encode())
    threading.Thread(target=run, daemon=True).start()
    return board, path


wifi = FakeBoard("ESP32")
KEY = {"value": ""}


class EspHandler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        if u.path != "/cmd":
            body, code = b"EDITH board", 200
        elif q.get("key", [""])[0] != KEY["value"]:
            body, code = b"ERR wrong key", 403
        else:
            body, code = wifi.handle(q.get("q", [""])[0]).encode(), 200
        self.send_response(code)
        self.send_header("Content-Type", "text/plain")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


esp = http.server.ThreadingHTTPServer(("127.0.0.1", 11700), EspHandler)
threading.Thread(target=esp.serve_forever, daemon=True).start()

DEVICES = [
    {"name": "lamp", "type": "switch", "pin": "13", "aliases": "desk light"},
    {"name": "fan", "type": "switch", "pin": "8", "active_low": True},
    {"name": "led", "type": "dimmer", "pin": "5"},
    {"name": "door", "type": "servo", "pin": "4", "open_angle": 90, "close_angle": 0},
    {"name": "room sensor", "type": "sensor", "pin": "2", "sensor": "dht11"},
    {"name": "distance sensor", "type": "sensor", "pin": "12", "pin2": "14", "sensor": "ultrasonic"},
]

# ---------------------------------------------------------------------- off by default, validation
hw = call("/api/hardware")
check("hardware is off by default, with a key made", hw["config"]["connection"] == "off" and len(hw["config"]["key"]) == 16, hw)
check("commands don't touch hardware while it's off", say("turn on the lamp")[0] != "edith" or "lamp" not in say("turn on the lamp")[1].lower())
for bad, why in [({"host": "8.8.8.8"}, "internet address"), ({"host": "evil.example.com"}, "internet name"),
                 ({"port": "rm -rf"}, "bad port"), ({"connection": "bluetooth"}, "bad connection"),
                 ({"devices": [{"name": "lamp", "type": "switch", "pin": "13"}] * 2}, "duplicate names"),
                 ({"devices": [{"name": "x", "type": "switch", "pin": "13; drop"}]}, "bad pin"),
                 ({"devices": [{"name": "<script>", "type": "switch", "pin": "13"}]}, "bad name"),
                 ({"devices": [{"name": f"d{i}", "type": "switch", "pin": "13"} for i in range(21)]}, "too many"),
                 ({"devices": [{"name": "us", "type": "sensor", "pin": "12", "sensor": "ultrasonic"}]}, "no echo pin")]:
    r = call("/api/hardware", bad, "PUT")
    check(f"rejects {why}", r.get("status") == 400 and r.get("error"), r)
for good in ["192.168.1.50", "10.0.0.7", "edith-board.local", "127.0.0.1:11700"]:
    r = call("/api/hardware", {"host": good}, "PUT")
    check(f"accepts {good}", r.get("config", {}).get("host") == good, r)

# ---------------------------------------------------------------------- demo board through chat
r = call("/api/hardware", {"connection": "demo", "devices": DEVICES}, "PUT")
check("devices saved", len(r["config"]["devices"]) == 6 and all(len(d["id"]) == 8 for d in r["config"]["devices"]), r)
t = call("/api/hardware/test", {})
check("demo board answers", t["ok"] and "demo" in t["message"], t)
cases = {
    "turn on the lamp": "lamp on", "lamp band karo": "lamp off", "switch on the desk light": "lamp on",
    "pankha chalao": "fan on", "fan off kar do": "fan off", "led 40%": "40%", "dim the led": "25%",
    "open the door": "Opening the door", "door band karo": "Closing the door", "turn the door to 45 degrees": "45°",
    "room temperature kitna hai": "°C in here", "what's the room temperature": "humidity",
    "how far is the object": "cm away", "kamre ka temperature batao": "°C", "is the lamp on?": "lamp on",
    "turn off all lights": "Turned off", "लैंप जलाओ": "lamp on", "what's on": "•",
}
for text, want in cases.items():
    who, reply = say(text)
    def norm(x):
        return x.lower().replace(" is ", " ").replace("done, ", "").replace("the ", "")
    check(f"demo: {text!r}", who == "edith" and norm(want) in norm(reply), (who, reply))
who, reply = say("what's the temperature")
check("plain 'what's the temperature' is still weather", "in here" not in reply, reply)
who, reply = say("what is a servo motor")
check("questions about hardware go to the AI", who != "edith", (who, reply))
call("/api/settings", {"pc_control": False}, "PUT")
who, reply = say("turn on the lamp")
check("commands switch also covers hardware", "switched off" in reply, reply)
call("/api/settings", {"pc_control": True}, "PUT")
d = call("/api/hardware/do", {"id": r["config"]["devices"][0]["id"], "op": "on"})
check("test button in the window works", d["ok"] and "lamp" in d["text"], d)

# ---------------------------------------------------------------------- fake Arduino over a (virtual) USB serial port
board, port = serial_board()
r = call("/api/hardware", {"connection": "usb", "port": port}, "PUT")
t = call("/api/hardware/test", {})
check("USB: finds the Arduino", t["ok"] and "Arduino Uno" in t["message"], t)
say("turn on the lamp")
check("USB: lamp on = D 13 1", "D 13 1" in board.lines, board.lines)
say("fan chalu karo")
check("USB: active-low relay on = D 8 0", "D 8 0" in board.lines, board.lines)
say("led 50%")
check("USB: 50% = P 5 128", "P 5 128" in board.lines, board.lines)
say("open the door")
check("USB: door open = S 4 90", "S 4 90" in board.lines, board.lines)
who, reply = say("room temperature kitna hai")
check("USB: DHT read", "27.4°C" in reply and "58%" in reply and "DHT 2 11" in board.lines, (reply, board.lines))
who, reply = say("how far is the object")
check("USB: ultrasonic read", "42 cm" in reply and "US 12 14" in board.lines, (reply, board.lines))

# ---------------------------------------------------------------------- fake ESP over Wi-Fi, with the key
cfg = call("/api/hardware", {"connection": "wifi", "host": "127.0.0.1:11700"}, "PUT")["config"]
KEY["value"] = "wrong-key"
t = call("/api/hardware/test", {})
check("Wi-Fi: wrong key is reported clearly", not t["ok"] and "key" in t["message"], t)
KEY["value"] = cfg["key"]
t = call("/api/hardware/test", {})
check("Wi-Fi: connects with EDITH's key", t["ok"] and "ESP32" in t["message"], t)
who, reply = say("turn on the lamp")
check("Wi-Fi: lamp on", "lamp" in reply.lower() and "on" in reply.lower() and "D 13 1" in wifi.lines, (reply, wifi.lines))
esp.shutdown()
who, reply = say("turn off the lamp")
check("Wi-Fi: board gone -> clear message, no crash", "couldn't" in reply.lower() and "wi-fi" in reply.lower(), reply)

# ---------------------------------------------------------------------- board code download has the key filled in
sketch = call("/api/hardware/sketch")
check("board code download includes this EDITH's key", isinstance(sketch, str) and f'"{cfg["key"]}"' in sketch
      and "CHANGE-ME-KEY\"" not in sketch.split("EDITH_KEY")[1][:40], sketch[:200] if isinstance(sketch, str) else sketch)
r = call("/api/hardware", {"new_key": True}, "PUT")
check("a new key can be made", r["config"]["key"] != cfg["key"], r)
call("/api/hardware", {"connection": "off"}, "PUT")

print("\n" + ("All passed" if not fails else f"{len(fails)} FAILED: {fails}"))
