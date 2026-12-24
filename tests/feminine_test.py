"""EDITH is a woman: in Hindi and Hinglish she says "main kar sakti hoon", not "sakta hoon", whatever brain answers."""
import os as _os, sys as _sys, tempfile as _tempfile  # where things are (run_tests.py sets these)
_HERE = _os.path.dirname(_os.path.abspath(__file__))
_ROOT = _os.path.dirname(_HERE)
_TMP = _os.environ.get("EDITH_TEST_TMP") or _tempfile.gettempdir()
_URL = _os.environ.get("EDITH_TEST_URL", "http://127.0.0.1:8777")
_MOCK = _os.environ.get("EDITH_TEST_MOCK", "http://127.0.0.1:11500")
import json, re, sys, urllib.request
sys.path.insert(0, _ROOT)
from edith_core.hindi import feminine as F  # noqa: E402
fails, count = [], 0
def check(name, cond, detail=""):
    global count; count += 1
    if not cond: print(f"FAIL {name} -> {detail}"); fails.append(name)
for a, b in [("main kar sakta hoon", "main kar sakti hoon"), ("main dhyaan deta hoon", "main dhyaan deti hoon"),
             ("main samajh raha hu", "main samajh rahi hu"), ("main accha hoon", "main acchi hoon"),
             ("main bata dunga, main karunga", "main bata dungi, main karungi"), ("मैं कर सकता हूँ", "मैं कर सकती हूँ"),
             ("मैं बताऊँगा, मैं करूँगा", "मैं बताऊँगी, मैं करूँगी"), ("मैं बताऊँगा। मैं जा रहा हूँ।", "मैं बताऊँगी। मैं जा रही हूँ।"),
             ("aap kar sakte hain, tum kar sakte ho, wo gaya, woh karega", "aap kar sakte hain, tum kar sakte ho, wo gaya, woh karega"),
             ("main aapki sevika hoon", "main aapki sevika hoon"), ("main EDITH hoon, main theek hoon", "main EDITH hoon, main theek hoon"),
             ("Here is the data. I can do that.", "Here is the data. I can do that."), ("वो गया, आप जाएंगे", "वो गया, आप जाएंगे")]:
    check(f"{a!r}", F(a) == b, F(a))

B = _URL
T = re.search(r'edith-token" content="([^"]+)"', urllib.request.urlopen(B + "/").read().decode()).group(1)
def call(path, body=None, method=None):
    req = urllib.request.Request(B + path, data=json.dumps(body).encode() if body is not None else None,
                                 method=method or ("POST" if body is not None else "GET"),
                                 headers={"Content-Type": "application/json", "X-Edith-Token": T})
    with urllib.request.urlopen(req, timeout=60) as r:
        t = r.read().decode()
    return [json.loads(l) for l in t.splitlines() if l.strip()] if t.startswith('{"type"') else json.loads(t or "{}")
for mode in ("ollama", "auto"):
    open((_TMP + "/mock_ollama_calls.jsonl"), "w").close()
    ev = call("/api/chat", dict(provider=mode, model="auto", messages=[{"role": "user", "content": "hinglishtest tum kya kar sakti ho", "images": []}]))
    text = "".join(e["text"] for e in ev if e["type"] == "text")
    check(f"{mode}: she says sakti hoon, rahi hoon, dungi", "baat kar sakti hoon" in text and "samajh rahi hoon" in text
          and "bata dungi" in text and "sakta hoon. " not in text, text[:160])
    check(f"{mode}: Devanagari too", "मैं कर सकती हूँ और मैं बताऊँगी" in text, text[-60:])
    check(f"{mode}: code stays exactly as written", "print('main kar sakta hoon')" in text, text)
    check(f"{mode}: nothing lost or added", len(text) == len("Main Hindi aur English dono mein baat kar sakta hoon. Main abhi samajh raha hoon, aur main "
          "aapko bata dunga.\n\n```python\nprint('main kar sakta hoon')\n```\n\nमैं कर सकता हूँ और मैं बताऊँगा।"), len(text))
    sent = [json.loads(l) for l in open((_TMP + "/mock_ollama_calls.jsonl")) if "messages" in l]
    check(f"{mode}: her instructions say she's a woman", sent and "You are a woman" in sent[-1]["messages"][0]["content"])
# ---- her own sentences that end on a bare verb ("Main ... share karta.")
from edith_core.hindi import FeminineStream  # noqa: E402
def streamed(t):
    st, out = FeminineStream(), ""
    for i in range(0, len(t), 3):
        out += st.feed(t[i:i + 3])
    return out + st.flush()
for said, want in [
    ("Main tumhe ek din ka full break dekar bahut acchi tarah ka samay bitayaa karta. Main tumhari productivity ko badhane ke liye kuchh naye tips aur tricks share karta.",
     "Main tumhe ek din ka full break dekar bahut acchi tarah ka samay bitayaa karti. Main tumhari productivity ko badhane ke liye kuchh naye tips aur tricks share karti."),
    ("Main kal market gaya tha.", "Main kal market gayi thi."),
    ("Main tumhe batana chahta tha ki laptop garam hota hai.", "Main tumhe batana chahti thi ki laptop garam hota hai."),
    ("Agar tum mujhe break do, to main aaram karta.", "Agar tum mujhe break do, to main aaram karti."),
    ("Main yeh nahi kar sakta, lekin main tumhe ek tarika bata sakta hoon.", "Main yeh nahi kar sakti, lekin main tumhe ek tarika bata sakti hoon."),
    ("Main thak gaya hoon aur so raha tha.", "Main thak gayi hoon aur so rahi thi."),
    ("Main tumhari madad ki baat karta.", "Main tumhari madad ki baat karti."),
    ("Main kal Kolkata gaya.", "Main kal Kolkata gayi."),
    ("मैं तुम्हें बताना चाहता था कि लैपटॉप गरम है।", "मैं तुम्हें बताना चाहती थी कि लैपटॉप गरम है।"),
    ("मैं रोज़ पढ़ता।", "मैं रोज़ पढ़ती।"),
    # not about her: unchanged
    ("Main tumhe dekhti hoon aur tumhara laptop garam hota.", "Main tumhe dekhti hoon aur tumhara laptop garam hota."),
    ("Mera laptop slow chalta tha.", "Mera laptop slow chalta tha."),
    ("Woh roz gym jaata hai.", "Woh roz gym jaata hai."),
    ("वह रोज़ पढ़ता है।", "वह रोज़ पढ़ता है।"),
    ("Main problem yeh hai ki laptop slow chalta.", "Main problem yeh hai ki laptop slow chalta."),
    ("Main street was quiet and the data was fine.", "Main street was quiet and the data was fine."),
    ("Mujhe accha laga.", "Mujhe accha laga."),
    ("Main roz nashta karta.", "Main roz nashta karti."),
]:
    check(f"her sentence: {said[:40]!r}", F(said) == want, F(said))
    check(f"same when streamed: {said[:40]!r}", streamed(said) == want, streamed(said))

# whole sentences, who the subject is, and verb roots: checked whole and in different stream piece sizes
exec(open(_os.path.join(_HERE, "fem_cases_data.py")).read())
def streamed_by(t, pat):
    st, out = FeminineStream(), ""
    for p in re.findall(pat, t, re.S):
        out += st.feed(p)
    return out + st.flush()
for said, want in FEM_CASES:
    for name, got in [("whole", F(said)), ("tokens", streamed_by(said, r"\s*\S{1,4}")), ("3 letters", streamed_by(said, r".{1,3}")),
                      ("words", streamed_by(said, r"\s*\S+"))]:
        check(f"{name}: {said[:36]!r}", got == want, got[-120:])

print(f"{count} checks")
print("All passed" if not fails else f"{len(fails)} FAILED")
