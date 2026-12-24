# EDITH's automatic tests

34 test files with over 800 checks, many of them built from real messages that once went wrong. Every change to
EDITH is checked against all of them before it ships.

## Run them

From the EDITH folder, with EDITH's Python packages installed (the same ones `Start EDITH.bat` installs):

```
python tests/run_tests.py            # everything, about 10-15 minutes
python tests/run_tests.py --quick    # only the logic tests, about a minute
python tests/run_tests.py -k memory  # only tests whose name contains "memory"
```

You don't need Ollama, internet or API keys. Fake brains (`mock_apis.py`) stand in for Ollama, Gemini, Claude,
ChatGPT and OpenWeather and answer the same way every time, so the tests check EDITH's own code: what she runs, which
brain she picks, what she sends, and what she shows.

**Nothing on your PC changes.** Each whole-app test starts a separate copy of EDITH on a free port with a temporary
data folder, so your chats, memory and keys are never touched, even if your EDITH is open. The test copy never
uses Windows Credential Manager, so your saved API keys stay safe. Every command is a dry run: no app opens, no
volume changes, nothing is locked or closed. The temporary folder is deleted at the end unless something failed
(then its logs are kept and the path is printed).

All API keys in these files are made-up test keys (like `FAKE-gemini-key-for-tests`). They only work with the
fake brains in `mock_apis.py`, never with a real service.

## What's covered

**Logic tests** (no app started):

| File | What it checks |
|---|---|
| `intent_corpus_test.py` + `intent_corpus.py` | 87 messages: commands that must run, questions and advice that must never run anything ("15 minute ka timer lagana chahiye ya 25?"), and sums answered instantly |
| `stop_thinking_test.py` | when a thinking model is stopped: same answer reached again, going over the same steps, re-checking an answer after 3 minutes, multiple-choice options. Problems still making progress are never cut |
| `long_english_test.py`, `casual_words_test.py`, `language_test.py`, `app_match_test.py` | long English sentences, casual Hindi and Hinglish words, typos and app names |
| `localpick_test.py` | which local model gets which job (chat, code, maths, pictures) |
| `daily_test.py` | briefing, to-dos, study sessions, alarms, the file finder, clipboard and screen |
| `features_test.py`, `tones_test.py` | alarms and reminders that survive a restart, ringtones |
| `memory_learning_test.py`, `recall_test.py` | memory, taught phrases, learning from mistakes, memory across chats |
| `thinking_guard_test.py` | a model's thinking never leaks into its answer |

**Whole-app tests** (a test copy of EDITH with fake brains):

| File | What it checks |
|---|---|
| `understand_test.py`, `many_commands_test.py` | your own wording turned into commands, several commands in one message, "mat"/"don't" parts never running |
| `session_replay_test.py`, `chat_traps_test.py` | real conversations replayed turn by turn, and messages that once went wrong (a recipe read as "open notepad", weather made up in chat) |
| `handover_test.py`, `auto_answer_test.py`, `picture_test.py`, `speed_test.py` | picture reading and handing the question to the maths brain, stopping long thinking, "Answer now", picture size, timings |
| `feminine_test.py`, `hinglish_quality_test.py` | she always speaks as a woman in Hindi and Hinglish ("karti", not "karta"), and Hinglish replies |
| `daily_api_test.py`, `memory_api_test.py`, `recall_api_test.py`, `tones_api_test.py` | the same features through the app |
| `edith_api_test.py`, `switches_test.py`, `fallback_test.py` | brains, settings, the cloud backup when the local brain fails, each cloud provider |
| `hardware_test.py`, `weather_test.py` | Arduino/ESP boards and the weather |
| `security_test.py`, `keys_never_leak_test.py` | only EDITH's own window can talk to her, API keys never appear in replies, logs or files, unsafe uploads refused |

The on-screen tests (they drive the app in Chrome and take screenshots) aren't included here.
