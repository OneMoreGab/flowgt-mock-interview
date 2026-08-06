# Runbook — setup and failure modes

## Requirements

| | why | check |
|---|---|---|
| macOS | `say` provides the interviewer's voice; `avfoundation` the capture | — |
| `ffmpeg` | microphone capture | `ffmpeg -version`, else `brew install ffmpeg` |
| a whisper backend | transcription | `mock_session.py setup` |
| microphone permission for the terminal | capture | see below |

Linux and Windows are not supported by `mock_session.py` as written: the capture
uses avfoundation and the voice uses `say`. The interview can still be run by
having the candidate record themselves and read the questions from chat, then
transcribing with `transcribe.py` and skipping straight to step 6.

## Setting up whisper

```bash
python3 skills/mock-interview/scripts/mock_session.py setup
```

Creates `skills/mock-interview/.venv` and installs `mlx-whisper` on Apple
Silicon, `faster-whisper` elsewhere.

**If a whisper venv already exists on the machine, reuse it** — the models are
several gigabytes and there is no reason to hold two copies:

```bash
export MOCK_INTERVIEW_PYTHON=/path/to/existing/.venv/bin/python
# or, per session:
python3 scripts/mock_session.py start --dir "$S" --whisper-python /path/to/.venv/bin/python
```

The first run of each model downloads it. Do that **before** the interview
starts, by transcribing any short clip — a model download in the middle of a
timed interview ruins the session.

### The two tiers

| tier | when | model (mlx) | why |
|---|---|---|---|
| `live` | between questions | `whisper-small-mlx` | loads in ~2s in a fresh process; accurate enough to follow up on |
| `final` | once, on the whole recording | `whisper-large-v3-turbo` | this is what gets scored |

Each `hear` runs in a new process, so the model loads every time. That is why
`live` is small. Do not raise it to `large` for the live loop; a 15-second wait
after every answer wrecks the rhythm of the interview.

## Microphone permission

The **terminal application** needs microphone access, not Python and not
ffmpeg. On first capture macOS shows a prompt; if it was ever dismissed, no
prompt reappears and capture silently produces zero bytes.

Fix: System Settings → Privacy & Security → Microphone → enable the terminal
app (Terminal, iTerm, VS Code, Claude Code…) → **restart the app**. The restart
is required; the permission is read at launch.

`mock_session.py start` catches this — it waits for real bytes to arrive and
fails with `capture-failed` and the ffmpeg log rather than pretending to record.

## Failure modes

**`no-ffmpeg`** — `brew install ffmpeg`.

**`capture-failed`** — microphone permission (above), or the wrong `--device`.
Run `mock_session.py devices` and check the index. Note that virtual devices
(Teams, WeMeet, RØDE Connect Virtual, Loopback) appear in the list and capture
silence when the app that owns them is closed; prefer a physical input.

**`hear` returns `no-backend`** — whisper is not installed for the interpreter
in `session.json`'s `whisper_python`. Either run `setup` or set
`MOCK_INTERVIEW_PYTHON`. The interview can continue without it; only live
follow-ups degrade.

**`hear` returns empty text** — usually genuine silence: the candidate did not
speak, or spoke into a muted input. Check `duration` in the response. If it is
long and the text is empty, the input is dead — stop and fix it rather than
recording twenty minutes of nothing.

**`hear` returns `too-short`** — `hear` was run twice for one answer, or the
candidate said they were done before speaking. Just ask them to answer.

**`already-recording`** — a previous session in that directory never stopped.
`mock_session.py stop --dir <that dir>`, or use a new directory. Check for a
stray capture with `pgrep -fl avfoundation`.

**Transcript has the questions in it as candidate speech** — the spoken
questions leaked from the speakers into the microphone and were not caught.
`build_transcript.py` removes them by overlap and by text similarity to the
known question, but a leak that whisper merged into the same segment as the
candidate's first words survives. Headphones prevent this entirely. Check
`leaked_question_segments_dropped` in the output — a plausible number for a
speaker setup, zero for headphones.

**The recording is silent but `interview.wav` is the right length** — the
capture ran against an input receiving no signal. Check the system input device
and level, then confirm `--device` matches it.

## What is written where

```
<session>/
  session.json             config and state (also: which python has whisper)
  audio.raw                the live capture, s16le / 16 kHz / mono
  interview.wav            the same audio, playable, written at `stop`
  turns.jsonl              every turn: text, kind, and its audio window
  slices/turn-NN.wav       per-answer clips used for live transcription
  ffmpeg.log               capture errors
  whisper.json             the full transcription, cached
  interview.srt/.txt       the transcript
  interview.candidate.srt  candidate only
  interview.meta.json      timing and pace
```

Nothing leaves the machine. The session directory holds the candidate's voice
and CV-derived questions — treat it as personal data, and put it somewhere the
user chooses rather than a temp directory they will forget about.

Re-running `build_transcript.py --segments-json <session>/whisper.json` rebuilds
the transcript without paying for transcription again — useful after fixing a
turn log or changing the leak threshold.
