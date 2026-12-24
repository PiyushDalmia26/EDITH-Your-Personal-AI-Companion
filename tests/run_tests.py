"""Run EDITH's automatic tests with one command, from the EDITH folder:

    python tests/run_tests.py            all tests (about 10-15 minutes)
    python tests/run_tests.py -k memory  only the tests whose name contains "memory"
    python tests/run_tests.py --quick    only the logic tests (about a minute)

You don't need Ollama, internet or API keys: fake brains (tests/mock_apis.py) stand in for Ollama, Gemini, Claude,
ChatGPT and OpenWeather, and give the same kinds of answers every time.

Nothing on your PC changes, and your EDITH isn't touched:
- a separate copy of EDITH runs on its own free port, with a temporary data folder (never your chats, memory or keys)
- it never uses Windows Credential Manager, so your saved API keys are safe
- every command is a dry run: no app opens, no volume changes, nothing is locked or closed
- the temporary folder is deleted at the end
"""
import argparse
import math
import os
import shutil
import socket
import struct
import subprocess
import sys
import tempfile
import time
import urllib.request
import wave

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
LISTS = dict(line.split("=", 1) for line in open(os.path.join(HERE, "_lists.txt"), encoding="utf-8").read().split())
UNIT, APP = LISTS["UNIT"].split(","), LISTS["APP"].split(",")
SLOW_THINKING = {"auto_answer_test"}           # these get a 3-second thinking limit, so a test doesn't wait minutes
PLAIN = set(LISTS.get("PLAIN", "").split(","))  # these run without the fake screen, clipboard, files and battery

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def make_fixtures(tmp):
    """The fake files the tests look for: a home folder to search, a screenshot, a clipboard picture, a sound."""
    home = os.path.join(tmp, "fakehome")
    files = {
        "Documents/Resume_Aarav_2026.pdf": b"%PDF-1.4 fake",
        "Documents/College/Physics/Physics Ch3 notes.pdf": b"%PDF-1.4 fake",
        "Documents/College/Physics/Lab report 2.docx": b"PK fake docx.",
        "Documents/College/Physics/old physics notes.txt": b"old notes ...",
        "Downloads/DSA_Assignment_2.pdf": b"%PDF-1.4 fake",
        "Downloads/signals and systems.pptx": b"PK fake pptx.",
        "Downloads/setup_tool.exe": b"MZ",
        "Downloads/run_me.py": b"print('hi')\n",
        "Desktop/todo notes.txt": b"Signals: revise Fourier series. Physics: chapter 3 numericals.\n",
        "Desktop/passwords.txt": b"example file: not a real password\n",   # EDITH must refuse to read it
    }
    for rel, data in files.items():
        path = os.path.join(home, *rel.split("/"))
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as f:
            f.write(data)
    old = time.time() - 90 * 86400                          # "old physics notes" really is older
    os.utime(os.path.join(home, "Documents", "College", "Physics", "old physics notes.txt"), (old, old))
    os.makedirs(os.path.join(home, "Pictures"), exist_ok=True)
    shutil.copy(os.path.join(HERE, "fixtures", "snip.png"), os.path.join(home, "Pictures", "snip.png"))
    shutil.copy(os.path.join(HERE, "fixtures", "fake_screen.png"), os.path.join(tmp, "fake_screen.png"))
    with wave.open(os.path.join(tmp, "tone.wav"), "wb") as w:   # a 3-second beep for the custom ringtone test
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(22050)
        w.writeframes(b"".join(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 660 * i / 22050)))
                               for i in range(22050 * 3)))


def base_env(tmp):
    env = dict(os.environ)
    env.update(EDITH_TEST_TMP=tmp, EDITH_DRY_ACTIONS="1", EDITH_NO_KEYRING="1", EDITH_NO_HOTKEY="1",
               EDITH_HEADLESS="1", PYTHONIOENCODING="utf-8", PYTHONUTF8="1")
    return env


def summary(output):
    lines = [line for line in output.strip().splitlines() if line.strip()]
    last = lines[-1] if lines else "(no output)"
    passed = sum(1 for line in lines if line.startswith("PASS "))
    right = [line for line in lines if " of " in line and line.endswith(" right")]
    ok = last.strip() == "All passed"
    return ok, last, passed, right, [line for line in lines if line.startswith("FAIL")]


class App:
    """A fresh EDITH (and its fake brains) for one whole-app test."""

    def __init__(self, tmp):
        self.tmp, self.procs = tmp, []

    def start(self, slow_thinking=False, plain=False):
        data = os.path.join(self.tmp, "edithdata")
        shutil.rmtree(data, ignore_errors=True)
        for name in os.listdir(self.tmp):
            if name.startswith("mock_last_") or name == "mock_ollama_calls.jsonl":
                os.remove(os.path.join(self.tmp, name))
        self.mock_port, self.port = free_port(), free_port()
        mock = f"127.0.0.1:{self.mock_port}"
        env = base_env(self.tmp)
        log = open(os.path.join(self.tmp, "mock.log"), "w", encoding="utf-8")
        self.procs.append(subprocess.Popen([sys.executable, os.path.join(HERE, "mock_apis.py"), str(self.mock_port)],
                                           cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT))
        self._wait(f"http://{mock}/api/tags")
        env.update(EDITH_DATA_DIR=data, EDITH_OLLAMA_HOST=mock, EDITH_ANTHROPIC_BASE=f"http://{mock}",
                   EDITH_OPENAI_BASE=f"http://{mock}", EDITH_GEMINI_BASE=f"http://{mock}",
                   EDITH_OPENWEATHER_BASE=f"http://{mock}", EDITH_DEBUG="1", EDITH_TEST_FREE_RAM="2000000000",
                   EDITH_KOKORO_DIR=os.path.join(self.tmp, "kokoro"), EDITH_TEST_AUDIO_OUT=os.path.join(self.tmp, "vout"),
                   EDITH_FAKE_SCREEN=os.path.join(self.tmp, "fake_screen.png"),
                   EDITH_FAKE_CLIPBOARD="Photosynthesis converts light energy into chemical energy in plants.",
                   EDITH_SEARCH_ROOTS=os.pathsep.join(os.path.join(self.tmp, "fakehome", d)
                                                      for d in ("Documents", "Downloads", "Desktop", "Pictures")),
                   EDITH_FAKE_BATTERY="18,0", EDITH_TEST_URL=f"http://127.0.0.1:{self.port}",
                   EDITH_TEST_MOCK=f"http://{mock}")
        if slow_thinking:
            env["EDITH_TEST_THINK_SECONDS"] = "3"
        if plain:
            for key in ("EDITH_FAKE_SCREEN", "EDITH_FAKE_CLIPBOARD", "EDITH_SEARCH_ROOTS", "EDITH_FAKE_BATTERY"):
                env.pop(key, None)
        self.env = env
        log = open(os.path.join(self.tmp, "edith.log"), "w", encoding="utf-8")
        self.procs.append(subprocess.Popen([sys.executable, os.path.join(ROOT, "edith.py"), "--no-window", "--port",
                                            str(self.port)], cwd=ROOT, env=env, stdout=log, stderr=subprocess.STDOUT))
        self._wait(f"http://127.0.0.1:{self.port}/api/ping")
        return env

    @staticmethod
    def _wait(url, seconds=60):
        end = time.time() + seconds
        while time.time() < end:
            try:
                urllib.request.urlopen(url, timeout=2).read()
                return
            except Exception:
                time.sleep(0.3)
        raise RuntimeError(f"{url} didn't start in {seconds} s")

    def stop(self):
        for p in self.procs:
            if p.poll() is None:
                p.terminate()
        for p in self.procs:
            try:
                p.wait(5)
            except subprocess.TimeoutExpired:
                p.kill()
        self.procs = []


def run(name, env, timeout):
    try:
        out = subprocess.run([sys.executable, os.path.join(HERE, name + ".py")], cwd=ROOT, env=env, timeout=timeout,
                             capture_output=True, text=True, encoding="utf-8", errors="replace")
        return summary(out.stdout + "\n" + out.stderr)
    except subprocess.TimeoutExpired:
        return False, f"took longer than {timeout} s", 0, [], []


def main():
    ap = argparse.ArgumentParser(description="Run EDITH's automatic tests")
    ap.add_argument("-k", help="only tests whose name contains this")
    ap.add_argument("--quick", action="store_true", help="only the logic tests (no app started)")
    ap.add_argument("--keep", action="store_true", help="keep the temporary folder (logs) afterwards")
    args = ap.parse_args()
    pick = lambda names: [n for n in names if not args.k or args.k.lower() in n.lower()]
    unit, app = pick(UNIT), ([] if args.quick else pick(APP))
    tmp = tempfile.mkdtemp(prefix="edith-tests-")
    make_fixtures(tmp)
    results, started = [], time.time()
    print(f"EDITH tests: {len(unit)} logic tests, {len(app)} whole-app tests (temporary folder: {tmp})\n")
    env = base_env(tmp)
    env["EDITH_DATA_DIR"] = os.path.join(tmp, "unitdata")
    for name in unit:
        ok, last, passed, right, fails = run(name, env, 300)
        results.append((name, ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name:<26} {right[-1] if right else f'{passed} checks' if passed else last}")
        for f in fails[:5]:
            print("      " + f[:200])
    app_runner = App(tmp)
    for name in app:
        try:
            env = app_runner.start(slow_thinking=name in SLOW_THINKING, plain=name in PLAIN)
            ok, last, passed, right, fails = run(name, env, 400)
        except Exception as e:
            ok, last, passed, right, fails = False, f"couldn't start EDITH for this test: {e}", 0, [], []
        finally:
            app_runner.stop()
        results.append((name, ok))
        print(f"{'PASS' if ok else 'FAIL'}  {name:<26} {f'{passed} checks' if passed else last}")
        for f in (fails or ([] if ok else [last]))[:5]:
            print("      " + f[:200])
    bad = [n for n, ok in results if not ok]
    mins = (time.time() - started) / 60
    print(f"\n{len(results) - len(bad)} of {len(results)} test groups passed in {mins:.1f} min." +
          (f" Failed: {', '.join(bad)}. Logs: {tmp}" if bad else ""))
    if not bad and not args.keep:
        shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
