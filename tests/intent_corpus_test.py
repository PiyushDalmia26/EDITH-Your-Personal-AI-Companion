import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import os, sys
sys.path.insert(0, _ROOT); sys.path.insert(0, _HERE)
os.environ.setdefault("EDITH_DATA_DIR", (_TMP + "/intent_corpus_data"))
from edith_core import actions, hardware  # noqa: E402
from intent_corpus import ACTION_KINDS, DO, NO, INFO  # noqa: E402
one = lambda t: hardware.detect(t, {}) or actions.detect(t)
bad = 0
for text in DO:
    k = [c.kind for c in actions.detect_many(text, one)]
    if not any(x in ACTION_KINDS for x in k):
        bad += 1; print(f"FAIL should DO   {text!r} -> {k}")
for text in NO:
    k = [c.kind for c in actions.detect_many(text, one)]
    if any(x in ACTION_KINDS for x in k):
        bad += 1; print(f"FAIL must NOT do {text!r} -> {k}")
for text in INFO:
    k = [c.kind for c in actions.detect_many(text, one)]
    if k != ["instant"]:
        bad += 1; print(f"FAIL instant     {text!r} -> {k}")
total = len(DO) + len(NO) + len(INFO)
print(f"{total - bad} of {total} right")
print("All passed" if not bad else f"{bad} FAILED")
