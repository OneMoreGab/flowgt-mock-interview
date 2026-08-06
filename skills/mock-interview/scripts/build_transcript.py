#!/usr/bin/env python3
"""
build_transcript.py — turn a finished mock-interview session into the
transcript files that interview-analysis expects.

It merges two sources that share one clock:

  turns.jsonl    the interviewer's turns. Exact text (we wrote the questions)
                 with the precise audio window in which each was spoken aloud.
  interview.wav  the microphone recording, transcribed in full by whisper.

Because the interviewer's speaking windows are known exactly, any whisper
segment sitting inside one is the spoken question bleeding from the speakers
back into the microphone. Those segments are dropped and replaced with the
authoritative question text. What survives is the candidate, and only the
candidate — so the filler-word counts in the analysis report are measuring the
right person.

Outputs, next to the session:
  interview.srt            full transcript, speaker-labelled, timestamped
  interview.txt            same thing as plain text
  interview.candidate.srt  candidate turns only (exact disfluency stats)
  interview.meta.json      per-question timing, answer lengths, pace

Usage
    python3 build_transcript.py --dir SESSION_DIR
    python3 build_transcript.py --dir SESSION_DIR --language en --tier final
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from difflib import SequenceMatcher
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
SKILL_DIR = SCRIPT_DIR.parent

INTERVIEWER = "INTERVIEWER"
CANDIDATE = "CANDIDATE"

# A segment lying this far inside an interviewer window is leaked question audio.
LEAK_OVERLAP = 0.5
# …or it reads this much like the question we know was being spoken there.
# Whisper stretches segments across the surrounding silence, so the overlap
# ratio alone under-counts a leak that is unmistakable from the text.
LEAK_SIMILARITY = 0.6


def stamp(seconds: float) -> str:
    ms = int(round(max(0.0, seconds) * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def mmss(seconds: float) -> str:
    seconds = max(0, int(round(seconds)))
    return f"{seconds // 60:02d}:{seconds % 60:02d}"


def overlap(a_start: float, a_end: float, b_start: float, b_end: float) -> float:
    return max(0.0, min(a_end, b_end) - max(a_start, b_start))


def normalize(text: str) -> str:
    return re.sub(r"[^a-z0-9一-鿿 ]+", "", text.lower()).strip()


def similarity(a: str, b: str) -> float:
    a, b = normalize(a), normalize(b)
    if not a or not b:
        return 0.0
    return SequenceMatcher(None, a, b).ratio()


def is_leak(segment: dict, windows: list[tuple[float, float, str]]) -> bool:
    """Is this whisper segment the spoken question bleeding back into the mic?

    Two independent tells, either of which is enough:
      1. most of the segment sits inside a window where we were talking;
      2. the segment reads like the question we know was spoken there.

    The second matters because whisper pads segments out over the silence
    around speech, which dilutes the overlap ratio of a real leak.
    """
    start, end = float(segment["start"]), float(segment["end"])
    span = max(0.001, end - start)
    for win_start, win_end, question in windows:
        shared = overlap(start, end, win_start, win_end)
        if shared <= 0:
            continue
        if shared / span >= LEAK_OVERLAP:
            return True
        if similarity(segment["text"], question) >= LEAK_SIMILARITY:
            return True
    return False


def load_turns(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text().splitlines() if line.strip()]


def transcribe_full(audio: Path, python_bin: str, tier: str, language: str,
                    model: str | None, prompt: str | None) -> dict:
    command = [
        python_bin, str(SCRIPT_DIR / "transcribe.py"), str(audio),
        "--tier", tier, "--language", language, "--format", "json",
    ]
    if model:
        command += ["--model", model]
    if prompt:
        command += ["--initial-prompt", prompt]

    print(f"Transcribing {audio.name} with the `{tier}` model — this takes a while…",
          file=sys.stderr)
    proc = subprocess.run(command, capture_output=True, text=True)
    if proc.returncode != 0:
        try:
            return json.loads(proc.stdout)
        except json.JSONDecodeError:
            return {"ok": False, "reason": "transcribe-failed", "stderr": proc.stderr[-2000:]}
    return json.loads(proc.stdout)


def build_events(turns: list[dict], segments: list[dict]) -> tuple[list[dict], int]:
    """Interleave the known interviewer turns with the candidate's speech."""
    windows = [
        (float(t["audio_start"]), float(t["audio_end"]), t.get("text", ""))
        for t in turns
        if t.get("speaker") == "interviewer" and t.get("spoken")
    ]

    events, leaked = [], 0
    for turn in turns:
        if turn.get("speaker") != "interviewer":
            continue
        start = float(turn["audio_start"])
        end = float(turn["audio_end"])
        events.append({
            "speaker": INTERVIEWER,
            "start": start,
            # A silent (--no-speak) turn has a zero-width window; give it a
            # readable duration so it does not collapse in the SRT.
            "end": end if end > start else start + 2.0,
            "text": turn["text"].strip(),
            "kind": turn.get("kind", "question"),
        })

    for segment in segments:
        if is_leak(segment, windows):
            leaked += 1
            continue
        events.append({
            "speaker": CANDIDATE,
            "start": float(segment["start"]),
            "end": float(segment["end"]),
            "text": segment["text"].strip(),
            "kind": "answer",
        })

    events.sort(key=lambda event: (event["start"], event["speaker"] != INTERVIEWER))
    return events, leaked


def write_srt(events: list[dict], path: Path, label: bool = True):
    blocks = []
    for i, event in enumerate(events, start=1):
        prefix = f"[{event['speaker']}] " if label else ""
        blocks.append(
            f"{i}\n{stamp(event['start'])} --> {stamp(event['end'])}\n{prefix}{event['text']}\n"
        )
    path.write_text("\n".join(blocks))


def write_txt(events: list[dict], path: Path):
    lines = []
    current = None
    for event in events:
        if event["speaker"] != current:
            lines.append("")
            lines.append(f"[{mmss(event['start'])}] {event['speaker']}:")
            current = event["speaker"]
        lines.append(event["text"])
    path.write_text("\n".join(lines).strip() + "\n")


def build_meta(turns: list[dict], events: list[dict], config: dict, leaked: int) -> dict:
    """Pair each interviewer question with the answer that followed it."""
    questions = [t for t in turns if t.get("speaker") == "interviewer"]
    pairs = []

    for i, question in enumerate(questions):
        answer_start = float(question["audio_end"])
        answer_end = (
            float(questions[i + 1]["audio_start"]) if i + 1 < len(questions)
            else max((e["end"] for e in events), default=answer_start)
        )
        spoken = [
            e for e in events
            if e["speaker"] == CANDIDATE and e["start"] >= answer_start - 0.5 and e["end"] <= answer_end + 0.5
        ]
        words = sum(len(e["text"].split()) for e in spoken)
        # Time actually spent talking, not the gap between questions — a long
        # silence before answering should not read as a long answer.
        talk_time = sum(e["end"] - e["start"] for e in spoken)
        pairs.append({
            "index": i + 1,
            "kind": question.get("kind", "question"),
            "asked_at": mmss(question["audio_start"]),
            "asked_at_seconds": round(float(question["audio_start"]), 1),
            "question": question["text"].strip(),
            "answer_duration": mmss(talk_time),
            "answer_duration_seconds": round(talk_time, 1),
            "answer_words": words,
            "wpm": round(words / (talk_time / 60), 1) if talk_time > 5 else None,
        })

    total = max((e["end"] for e in events), default=0.0)
    candidate_time = sum(e["end"] - e["start"] for e in events if e["speaker"] == CANDIDATE)
    return {
        "generated_by": "flowgt mock-interview",
        "started_at": config.get("started_at"),
        "ended_at": config.get("ended_at"),
        "duration": mmss(total),
        "duration_seconds": round(total, 1),
        "target_minutes": config.get("target_minutes"),
        "language": config.get("language"),
        "candidate_speaking_time": mmss(candidate_time),
        "candidate_share_percent": round(candidate_time / total * 100) if total else 0,
        "questions": len(questions),
        "followups": len([q for q in questions if q.get("kind") in ("followup", "probe")]),
        "leaked_question_segments_dropped": leaked,
        "exchanges": pairs,
        "note": "Speakers are separated exactly: interviewer lines are the scripted "
                "question text, candidate lines are whisper output with the "
                "interviewer's speaking windows removed. Disfluency counts run on "
                "interview.candidate.srt measure the candidate only.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--dir", required=True, help="the session directory")
    parser.add_argument("--audio", help="override the recording path")
    parser.add_argument("--tier", default="final", choices=["live", "final"])
    parser.add_argument("--model")
    parser.add_argument("--language")
    parser.add_argument("--initial-prompt", help="vocabulary hint: company, product and tool names")
    parser.add_argument("--segments-json", help="reuse an existing transcribe.py JSON instead of re-running whisper")
    parser.add_argument("--stem", default="interview")
    args = parser.parse_args()

    directory = Path(args.dir).expanduser().resolve()
    config_path = directory / "session.json"
    if not config_path.exists():
        print(json.dumps({"ok": False, "reason": "no-session", "dir": str(directory)}), file=sys.stderr)
        sys.exit(1)
    config = json.loads(config_path.read_text())

    audio = Path(args.audio).expanduser() if args.audio else directory / "interview.wav"
    if not audio.exists():
        print(json.dumps({
            "ok": False, "reason": "no-audio", "path": str(audio),
            "hint": "Run `mock_session.py stop --dir …` first — it converts the raw capture to WAV.",
        }), file=sys.stderr)
        sys.exit(1)

    if args.segments_json:
        result = json.loads(Path(args.segments_json).expanduser().read_text())
    else:
        result = transcribe_full(
            audio,
            config.get("whisper_python", sys.executable),
            args.tier,
            args.language or config.get("language", "en"),
            args.model,
            args.initial_prompt,
        )

    if not result.get("ok"):
        print(json.dumps(result, ensure_ascii=False, indent=2), file=sys.stderr)
        sys.exit(1)

    (directory / "whisper.json").write_text(json.dumps(result, ensure_ascii=False, indent=2))

    turns = load_turns(directory / "turns.jsonl")
    events, leaked = build_events(turns, result["segments"])

    srt_path = directory / f"{args.stem}.srt"
    txt_path = directory / f"{args.stem}.txt"
    candidate_path = directory / f"{args.stem}.candidate.srt"
    meta_path = directory / f"{args.stem}.meta.json"

    write_srt(events, srt_path)
    write_txt(events, txt_path)
    write_srt([e for e in events if e["speaker"] == CANDIDATE], candidate_path, label=False)

    meta = build_meta(turns, events, config, leaked)
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2))

    json.dump({
        "ok": True,
        "transcript": str(srt_path),
        "plain_text": str(txt_path),
        "candidate_only": str(candidate_path),
        "meta": str(meta_path),
        "audio": str(audio),
        "duration": meta["duration"],
        "questions": meta["questions"],
        "candidate_share_percent": meta["candidate_share_percent"],
        "leaked_question_segments_dropped": leaked,
        "next": "Hand `transcript` (or `candidate_only` for exact filler stats), the "
                "audio, the CV and the JD to the interview-analysis skill.",
    }, sys.stdout, ensure_ascii=False, indent=2)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
