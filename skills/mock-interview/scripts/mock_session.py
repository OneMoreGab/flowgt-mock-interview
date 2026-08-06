#!/usr/bin/env python3
"""
mock_session.py — local recorder + text-to-speech controller for the
mock-interview skill.

Everything runs on this machine. ffmpeg captures the microphone to raw PCM,
macOS `say` reads the interviewer's questions aloud, and whisper (mlx-whisper /
faster-whisper / openai-whisper) transcribes. Nothing is uploaded anywhere.

Why raw PCM instead of a normal audio file
------------------------------------------
Every timestamp this script reports is derived from the SIZE of the raw capture
file, not from wall-clock time. With s16le / 16 kHz / mono,

    position_in_seconds = bytes / 32000

exactly. That means ffmpeg's start-up latency, a slow `say`, or the model
loading for a few seconds can never drift the interviewer's turns out of sync
with the candidate's audio. At `stop` the raw file is wrapped in a WAV header
(pure stdlib, no re-encode) so the result is a normal, playable file.

Subcommands
-----------
    devices                 list microphone inputs ffmpeg can see
    setup                   create .venv and install a whisper backend
    start   --dir D         begin recording
    ask     --dir D --text  speak an interviewer turn, log its audio window
    hear    --dir D         transcribe what the candidate just said
    note    --dir D --text  log a marker without speaking
    status  --dir D         elapsed time, turn count, time remaining
    stop    --dir D         end recording, write interview.wav

All subcommands print a single JSON object on stdout.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import wave
from pathlib import Path

SAMPLE_RATE = 16000
SAMPLE_WIDTH = 2  # s16le
CHANNELS = 1
BYTES_PER_SECOND = SAMPLE_RATE * SAMPLE_WIDTH * CHANNELS

SESSION_FILE = "session.json"
TURNS_FILE = "turns.jsonl"
RAW_FILE = "audio.raw"
WAV_FILE = "interview.wav"
FFMPEG_LOG = "ffmpeg.log"

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------

def emit(payload: dict, code: int = 0):
    """Print one JSON object and exit. Every subcommand ends here."""
    json.dump(payload, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")
    sys.exit(code)


def fail(reason: str, hint: str = "", **extra):
    emit({"ok": False, "reason": reason, "hint": hint, **extra}, code=1)


def mmss(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


class Session:
    """A session directory: config, the growing raw capture, and a turn log."""

    def __init__(self, directory: Path):
        self.dir = directory
        self.raw = directory / RAW_FILE
        self.turns_path = directory / TURNS_FILE
        self.config_path = directory / SESSION_FILE

    # -- config ----------------------------------------------------------
    def load(self) -> dict:
        if not self.config_path.exists():
            fail(
                "no-session",
                f"No session at {self.dir}. Run `mock_session.py start --dir {self.dir}` first.",
            )
        return json.loads(self.config_path.read_text())

    def save(self, config: dict):
        self.config_path.write_text(json.dumps(config, ensure_ascii=False, indent=2))

    # -- the audio timeline ----------------------------------------------
    def position(self) -> float:
        """Current position on the audio timeline, in seconds.

        Read straight off the raw file's size, so it can never drift.
        """
        try:
            return self.raw.stat().st_size / BYTES_PER_SECOND
        except FileNotFoundError:
            return 0.0

    def slice_wav(self, start: float, end: float, out_path: Path) -> float:
        """Copy [start, end) of the raw capture into a real WAV file.

        Returns the duration actually written. Uses byte arithmetic only — no
        ffmpeg, and safe to call while ffmpeg is still appending.
        """
        start = max(0.0, start)
        end = max(start, end)
        start_byte = int(start * BYTES_PER_SECOND) // SAMPLE_WIDTH * SAMPLE_WIDTH
        end_byte = int(end * BYTES_PER_SECOND) // SAMPLE_WIDTH * SAMPLE_WIDTH

        with open(self.raw, "rb") as handle:
            handle.seek(start_byte)
            pcm = handle.read(end_byte - start_byte)

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with wave.open(str(out_path), "wb") as wav:
            wav.setnchannels(CHANNELS)
            wav.setsampwidth(SAMPLE_WIDTH)
            wav.setframerate(SAMPLE_RATE)
            wav.writeframes(pcm)
        return len(pcm) / BYTES_PER_SECOND

    # -- the turn log ----------------------------------------------------
    def append_turn(self, record: dict) -> dict:
        record.setdefault("index", len(self.turns()) + 1)
        with open(self.turns_path, "a") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
        return record

    def turns(self) -> list[dict]:
        if not self.turns_path.exists():
            return []
        return [
            json.loads(line)
            for line in self.turns_path.read_text().splitlines()
            if line.strip()
        ]

    def last_interviewer_end(self) -> float:
        """Audio position where the interviewer last stopped speaking."""
        for turn in reversed(self.turns()):
            if turn.get("speaker") == "interviewer":
                return float(turn.get("audio_end", 0.0))
        return 0.0

    def last_heard_end(self) -> float:
        for turn in reversed(self.turns()):
            if turn.get("speaker") == "candidate":
                return float(turn.get("audio_end", 0.0))
        return 0.0


# --------------------------------------------------------------------------
# microphone discovery
# --------------------------------------------------------------------------

DEVICE_LINE = re.compile(r"\[(\d+)\]\s+(.+?)\s*$")


def list_audio_devices() -> list[dict]:
    if not shutil.which("ffmpeg"):
        fail("no-ffmpeg", "ffmpeg is required. Install it with `brew install ffmpeg`.")

    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-f", "avfoundation", "-list_devices", "true", "-i", ""],
        capture_output=True,
        text=True,
    )
    devices, in_audio = [], False
    for line in proc.stderr.splitlines():
        if "AVFoundation audio devices" in line:
            in_audio = True
            continue
        if "AVFoundation video devices" in line:
            in_audio = False
            continue
        if not in_audio:
            continue
        match = DEVICE_LINE.search(line)
        if match:
            devices.append({"index": int(match.group(1)), "name": match.group(2)})
    return devices


# --------------------------------------------------------------------------
# text to speech
# --------------------------------------------------------------------------

VOICE_LINE = re.compile(r"^(.+?)\s{2,}([a-z]{2}_[A-Z]{2})\s")

# Preferred voices per locale, best first. These are the modern, natural-sounding
# macOS voices; the novelty voices (Bells, Bubbles, …) share the same locale tag
# and must never be picked by accident.
VOICE_PREFERENCE = {
    "en_NZ": ["Rishi"],
    "en_AU": ["Karen", "Lee"],
    "en_GB": ["Daniel", "Serena", "Kate"],
    "en_US": ["Samantha", "Alex", "Evan", "Ava"],
    "zh_CN": ["Tingting", "Meijia", "Sinji"],
}


def available_voices() -> list[tuple[str, str]]:
    if not shutil.which("say"):
        return []
    proc = subprocess.run(["say", "-v", "?"], capture_output=True, text=True)
    voices = []
    for line in proc.stdout.splitlines():
        match = VOICE_LINE.match(line)
        if match:
            voices.append((match.group(1).strip(), match.group(2)))
    return voices


def pick_voice(requested: str | None, locale: str) -> str | None:
    """Resolve a `say` voice: an explicit name wins, else the best for the locale."""
    voices = available_voices()
    if not voices:
        return None
    names = {name for name, _ in voices}

    if requested:
        if requested in names:
            return requested
        # tolerate "Karen (Enhanced)" style suffixes
        for name in names:
            if name.lower().startswith(requested.lower()):
                return name

    # exact locale, then any locale sharing the language (en_NZ -> en_AU -> en_*)
    language = locale.split("_")[0]
    ordered = [locale] + [
        loc for loc in VOICE_PREFERENCE if loc != locale and loc.startswith(language)
    ]
    for loc in ordered:
        for preferred in VOICE_PREFERENCE.get(loc, []):
            if preferred in names:
                return preferred
    for name, loc in voices:
        if loc == locale:
            return name
    for name, loc in voices:
        if loc.startswith(language):
            return name
    return None


def speak(text: str, voice: str | None, rate: int) -> bool:
    if not shutil.which("say"):
        return False
    command = ["say"]
    if voice:
        command += ["-v", voice]
    command += ["-r", str(rate), "--", text]
    return subprocess.run(command).returncode == 0


# --------------------------------------------------------------------------
# whisper plumbing
# --------------------------------------------------------------------------

def resolve_whisper_python(configured: str | None = None) -> str:
    """Find a python interpreter that has a whisper backend installed.

    Order: explicit flag / session config, $MOCK_INTERVIEW_PYTHON, the skill's
    own .venv, then whatever is running this script.
    """
    candidates = [
        configured,
        os.environ.get("MOCK_INTERVIEW_PYTHON"),
        str(SKILL_DIR / ".venv" / "bin" / "python"),
    ]
    for candidate in candidates:
        if candidate and Path(candidate).exists():
            return candidate
    return sys.executable


def transcribe(audio: Path, python_bin: str, tier: str, language: str, model: str | None) -> dict:
    command = [
        python_bin,
        str(SCRIPT_DIR / "transcribe.py"),
        str(audio),
        "--tier", tier,
        "--language", language,
        "--format", "json",
    ]
    if model:
        command += ["--model", model]
    proc = subprocess.run(command, capture_output=True, text=True)
    # transcribe.py reports its own failures as JSON on stdout and exits 1, so
    # parse stdout first — a non-zero exit still carries the useful reason.
    try:
        return json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {
            "ok": False,
            "reason": "transcribe-crashed",
            "stdout": proc.stdout[-1500:],
            "stderr": proc.stderr.strip()[-1500:],
        }


# --------------------------------------------------------------------------
# subcommands
# --------------------------------------------------------------------------

def cmd_devices(args):
    devices = list_audio_devices()
    emit({
        "ok": True,
        "devices": devices,
        "hint": "Pass the index of your microphone as --device when you start. "
                "Prefer a headset or an external mic; headphones stop the spoken "
                "questions leaking back into the recording.",
    })


def cmd_setup(args):
    venv = SKILL_DIR / ".venv"
    python_bin = venv / "bin" / "python"
    if not python_bin.exists():
        subprocess.run([sys.executable, "-m", "venv", str(venv)], check=True)

    is_apple_silicon = (
        sys.platform == "darwin"
        and subprocess.run(["uname", "-m"], capture_output=True, text=True).stdout.strip() == "arm64"
    )
    package = args.backend or ("mlx-whisper" if is_apple_silicon else "faster-whisper")

    subprocess.run([str(python_bin), "-m", "pip", "install", "--upgrade", "pip", "--quiet"], check=True)
    result = subprocess.run([str(python_bin), "-m", "pip", "install", package, "--quiet"])
    emit({
        "ok": result.returncode == 0,
        "python": str(python_bin),
        "backend": package,
        "ffmpeg": shutil.which("ffmpeg"),
        "say": shutil.which("say"),
        "hint": "Set MOCK_INTERVIEW_PYTHON to reuse a whisper venv you already have "
                "instead of installing a second copy of the models.",
    }, code=0 if result.returncode == 0 else 1)


def cmd_start(args):
    directory = Path(args.dir).expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    session = Session(directory)

    if session.config_path.exists():
        existing = session.load()
        if existing.get("state") == "recording":
            fail(
                "already-recording",
                f"A session is already running in {directory}. Stop it first, or use a new --dir.",
                pid=existing.get("pid"),
            )

    if not shutil.which("ffmpeg"):
        fail("no-ffmpeg", "ffmpeg is required. Install it with `brew install ffmpeg`.")

    voice = pick_voice(args.voice, args.locale)
    session.raw.write_bytes(b"")
    log_path = directory / FFMPEG_LOG

    command = [
        "ffmpeg", "-hide_banner", "-loglevel", "warning",
        "-f", "avfoundation",
        "-i", f":{args.device}",
        "-ac", str(CHANNELS),
        "-ar", str(SAMPLE_RATE),
        "-f", "s16le",
        "-flush_packets", "1",
        "-y", str(session.raw),
    ]
    with open(log_path, "wb") as log:
        process = subprocess.Popen(
            command,
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )

    # Give the capture a moment, then confirm bytes are actually arriving.
    # A denied microphone permission shows up here as a dead process or a
    # file that never grows.
    deadline = time.time() + 6.0
    while time.time() < deadline:
        time.sleep(0.25)
        if session.raw.stat().st_size > 0:
            break
        if process.poll() is not None:
            break

    if process.poll() is not None or session.raw.stat().st_size == 0:
        if process.poll() is None:
            process.terminate()
        log_text = log_path.read_text(errors="replace").strip()[-1200:]
        fail(
            "capture-failed",
            "ffmpeg could not capture the microphone. The usual cause is the "
            "terminal not having microphone permission: System Settings > Privacy "
            "& Security > Microphone, enable your terminal app, then restart it. "
            "Also check the --device index with `mock_session.py devices`.",
            device=args.device,
            ffmpeg_log=log_text,
        )

    config = {
        "state": "recording",
        "pid": process.pid,
        "device": args.device,
        "voice": voice,
        "rate": args.rate,
        "locale": args.locale,
        "language": args.language,
        "target_minutes": args.minutes,
        "whisper_python": resolve_whisper_python(args.whisper_python),
        "live_tier": args.live_tier,
        "started_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "dir": str(directory),
    }
    session.save(config)

    emit({
        "ok": True,
        "state": "recording",
        "dir": str(directory),
        "voice": voice or "(no `say` available — questions will be text only)",
        "device": args.device,
        "target_minutes": args.minutes,
        "whisper_python": config["whisper_python"],
        "hint": "Recording. Put headphones on. Ask the first question with "
                "`ask --text \"...\"`, then `hear` after the candidate answers.",
    })


def cmd_ask(args):
    session = Session(Path(args.dir).expanduser().resolve())
    config = session.load()

    audio_start = session.position()
    spoken = False
    if not args.no_speak:
        spoken = speak(args.text, config.get("voice"), config.get("rate", 180))
    audio_end = session.position()

    record = session.append_turn({
        "speaker": "interviewer",
        "kind": args.kind,
        "text": args.text,
        "audio_start": round(audio_start, 3),
        "audio_end": round(audio_end, 3),
        "spoken": spoken,
    })

    elapsed = session.position()
    target = config.get("target_minutes", 20) * 60
    emit({
        "ok": True,
        "turn": record["index"],
        "kind": args.kind,
        "spoken": spoken,
        "asked_at": mmss(audio_start),
        "elapsed": mmss(elapsed),
        "remaining": mmss(max(0, target - elapsed)),
        "over_time": elapsed > target,
        "hint": "Now wait for the candidate. When they say they are done, run `hear`.",
    })


def cmd_hear(args):
    session = Session(Path(args.dir).expanduser().resolve())
    config = session.load()

    # The answer runs from where the interviewer stopped talking to now. A short
    # lead-in guards against ffmpeg's write buffer clipping the first syllable.
    start = max(session.last_interviewer_end(), session.last_heard_end()) - args.lead_in
    end = session.position()
    duration = end - max(0.0, start)

    if duration < 1.0:
        fail(
            "too-short",
            "Less than a second of audio since the question. Did the candidate "
            "actually speak, or was `hear` run twice?",
            duration=round(duration, 2),
        )

    slice_path = session.dir / "slices" / f"turn-{len(session.turns()) + 1:02d}.wav"
    written = session.slice_wav(max(0.0, start), end, slice_path)

    result = transcribe(
        slice_path,
        config.get("whisper_python", sys.executable),
        args.tier or config.get("live_tier", "live"),
        args.language or config.get("language", "en"),
        args.model,
    )

    if not result.get("ok"):
        # No backend is a soft failure: the interview can continue with the
        # candidate typing a one-line gist so the interviewer can still probe.
        session.append_turn({
            "speaker": "candidate",
            "text": "",
            "audio_start": round(max(0.0, start), 3),
            "audio_end": round(end, 3),
            "duration": round(written, 3),
            "transcribed": False,
        })
        emit({
            "ok": False,
            "reason": result.get("reason", "transcribe-failed"),
            "detail": result.get("hint") or result.get("error") or result.get("stderr", ""),
            "duration": round(written, 1),
            "audio_saved": str(slice_path),
            "hint": "Live transcription is unavailable, but the recording is fine. "
                    "Ask the candidate for a one-line gist of what they just said, "
                    "keep interviewing, and transcribe the full recording at the end.",
        }, code=0)

    text = result.get("text", "").strip()
    words = len(text.split())
    session.append_turn({
        "speaker": "candidate",
        "text": text,
        "audio_start": round(max(0.0, start), 3),
        "audio_end": round(end, 3),
        "duration": round(written, 3),
        "words": words,
        "transcribed": True,
        "tier": result.get("tier"),
    })

    elapsed = session.position()
    target = config.get("target_minutes", 20) * 60
    emit({
        "ok": True,
        "text": text,
        "duration": round(written, 1),
        "duration_mmss": mmss(written),
        "words": words,
        "wpm": round(words / (written / 60), 1) if written > 2 else None,
        "elapsed": mmss(elapsed),
        "remaining": mmss(max(0, target - elapsed)),
        "over_time": elapsed > target,
        "hint": "This is a fast, rough transcription for follow-up purposes. "
                "Judge the substance, not the spelling.",
    })


def cmd_note(args):
    session = Session(Path(args.dir).expanduser().resolve())
    session.load()
    record = session.append_turn({
        "speaker": "system",
        "kind": args.kind,
        "text": args.text,
        "audio_start": round(session.position(), 3),
        "audio_end": round(session.position(), 3),
    })
    emit({"ok": True, "turn": record["index"], "at": mmss(session.position())})


def cmd_status(args):
    session = Session(Path(args.dir).expanduser().resolve())
    config = session.load()
    turns = session.turns()
    elapsed = session.position()
    target = config.get("target_minutes", 20) * 60

    questions = [t for t in turns if t.get("speaker") == "interviewer"]
    answers = [t for t in turns if t.get("speaker") == "candidate"]
    spoken_time = sum(t.get("duration", 0) for t in answers)

    emit({
        "ok": True,
        "state": config.get("state"),
        "elapsed": mmss(elapsed),
        "remaining": mmss(max(0, target - elapsed)),
        "over_time": elapsed > target,
        "questions_asked": len(questions),
        "answers_captured": len(answers),
        "candidate_speaking_time": mmss(spoken_time),
        "candidate_share": f"{spoken_time / elapsed * 100:.0f}%" if elapsed > 0 else "0%",
        "last_answer_duration": mmss(answers[-1].get("duration", 0)) if answers else None,
    })


def cmd_stop(args):
    directory = Path(args.dir).expanduser().resolve()
    session = Session(directory)
    config = session.load()

    pid = config.get("pid")
    if pid:
        # SIGINT lets ffmpeg flush and exit cleanly.
        try:
            os.kill(pid, signal.SIGINT)
            for _ in range(20):
                time.sleep(0.15)
                os.kill(pid, 0)
            os.kill(pid, signal.SIGKILL)
        except (ProcessLookupError, PermissionError):
            pass

    time.sleep(0.3)
    duration = session.position()
    wav_path = directory / WAV_FILE

    pcm = session.raw.read_bytes()
    with wave.open(str(wav_path), "wb") as wav:
        wav.setnchannels(CHANNELS)
        wav.setsampwidth(SAMPLE_WIDTH)
        wav.setframerate(SAMPLE_RATE)
        wav.writeframes(pcm)

    config["state"] = "stopped"
    config["duration_seconds"] = round(duration, 2)
    config["ended_at"] = time.strftime("%Y-%m-%dT%H:%M:%S")
    session.save(config)

    turns = session.turns()
    answers = [t for t in turns if t.get("speaker") == "candidate"]
    emit({
        "ok": True,
        "state": "stopped",
        "audio": str(wav_path),
        "duration": mmss(duration),
        "questions_asked": len([t for t in turns if t.get("speaker") == "interviewer"]),
        "answers_captured": len(answers),
        "turns": str(session.turns_path),
        "next": f"python3 {SCRIPT_DIR / 'build_transcript.py'} --dir {directory}",
        "hint": "Now build the final transcript, then hand it to interview-analysis.",
    })


# --------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    subparsers = parser.add_subparsers(dest="command", required=True)

    subparsers.add_parser("devices", help="list microphone inputs").set_defaults(func=cmd_devices)

    setup = subparsers.add_parser("setup", help="create .venv and install a whisper backend")
    setup.add_argument("--backend", help="mlx-whisper | faster-whisper | openai-whisper")
    setup.set_defaults(func=cmd_setup)

    start = subparsers.add_parser("start", help="begin recording")
    start.add_argument("--dir", required=True)
    start.add_argument("--device", default="0", help="avfoundation audio index (see `devices`)")
    start.add_argument("--voice", help="macOS `say` voice; auto-picked from --locale if omitted")
    start.add_argument("--locale", default="en_NZ", help="voice locale, e.g. en_NZ / en_AU / en_US / zh_CN")
    start.add_argument("--rate", type=int, default=180, help="speech rate in wpm")
    start.add_argument("--language", default="en", help="whisper language code for the answers")
    start.add_argument("--minutes", type=int, default=20, help="target interview length")
    start.add_argument("--live-tier", default="live", choices=["live", "final"])
    start.add_argument("--whisper-python", help="python interpreter that has whisper installed")
    start.set_defaults(func=cmd_start)

    ask = subparsers.add_parser("ask", help="speak an interviewer turn")
    ask.add_argument("--dir", required=True)
    ask.add_argument("--text", required=True)
    ask.add_argument("--kind", default="question", choices=["question", "followup", "probe", "intro", "wrap"])
    ask.add_argument("--no-speak", action="store_true", help="log the turn without reading it aloud")
    ask.set_defaults(func=cmd_ask)

    hear = subparsers.add_parser("hear", help="transcribe the answer just given")
    hear.add_argument("--dir", required=True)
    hear.add_argument("--tier", choices=["live", "final"])
    hear.add_argument("--model")
    hear.add_argument("--language")
    hear.add_argument("--lead-in", type=float, default=0.4, help="seconds of slack before the answer")
    hear.set_defaults(func=cmd_hear)

    note = subparsers.add_parser("note", help="log a marker without speaking")
    note.add_argument("--dir", required=True)
    note.add_argument("--text", required=True)
    note.add_argument("--kind", default="note")
    note.set_defaults(func=cmd_note)

    status = subparsers.add_parser("status", help="elapsed time and turn counts")
    status.add_argument("--dir", required=True)
    status.set_defaults(func=cmd_status)

    stop = subparsers.add_parser("stop", help="end recording and write interview.wav")
    stop.add_argument("--dir", required=True)
    stop.set_defaults(func=cmd_stop)

    return parser


def main():
    args = build_parser().parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
