#!/usr/bin/env python3
"""
transcribe.py — local speech-to-text for the mock-interview skill.

Wraps whichever whisper backend is installed (mlx-whisper on Apple Silicon,
faster-whisper elsewhere, openai-whisper as a last resort) behind one CLI so
the rest of the skill never has to care which one it is.

Two tiers, because they serve different purposes:

  live   a small, fast model. Used between questions so the interviewer can
         read the gist of an answer and ask a real follow-up. Spelling and
         punctuation do not matter here — turnaround does.
  final  the best model available. Used once, on the whole recording, to make
         the transcript that interview-analysis will score. Accuracy matters,
         a slow pass is fine.

Usage
    python3 transcribe.py AUDIO --tier live  --language en --format json
    python3 transcribe.py AUDIO --tier final --language en --format json --output out.json

Prints a JSON object: {ok, text, segments: [{start, end, text}], backend, model, tier}.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

# Backend -> tier -> model id. `live` favours load time (a fresh process loads
# the model on every call), `final` favours accuracy.
MODELS = {
    "mlx-whisper": {
        "live": "mlx-community/whisper-small-mlx",
        "final": "mlx-community/whisper-large-v3-turbo",
    },
    "faster-whisper": {
        "live": "small",
        "final": "large-v3",
    },
    "openai-whisper": {
        "live": "small",
        "final": "large-v3",
    },
}


def detect_backend(preferred: str | None = None) -> str | None:
    order = [preferred] if preferred else []
    order += ["mlx-whisper", "faster-whisper", "openai-whisper"]
    for name in order:
        if name == "mlx-whisper":
            try:
                import mlx_whisper  # noqa: F401
                return name
            except ImportError:
                continue
        if name == "faster-whisper":
            try:
                import faster_whisper  # noqa: F401
                return name
            except ImportError:
                continue
        if name == "openai-whisper":
            try:
                import whisper  # noqa: F401
                return name
            except ImportError:
                continue
    return None


def run_mlx(audio: Path, model: str, language: str, prompt: str | None) -> dict:
    import mlx_whisper

    kwargs = {"path_or_hf_repo": model}
    if language and language != "auto":
        kwargs["language"] = language
    if prompt:
        kwargs["initial_prompt"] = prompt
    result = mlx_whisper.transcribe(str(audio), **kwargs)
    segments = [
        {"start": float(s["start"]), "end": float(s["end"]), "text": s["text"].strip()}
        for s in result.get("segments", [])
    ]
    return {"text": result.get("text", "").strip(), "segments": segments}


def run_faster(audio: Path, model: str, language: str, prompt: str | None) -> dict:
    from faster_whisper import WhisperModel

    engine = WhisperModel(model, device="cpu", compute_type="int8")
    raw, _info = engine.transcribe(
        str(audio),
        language=None if language in ("", "auto") else language,
        initial_prompt=prompt,
        vad_filter=True,
    )
    segments = [
        {"start": float(s.start), "end": float(s.end), "text": s.text.strip()}
        for s in raw
    ]
    return {"text": " ".join(s["text"] for s in segments).strip(), "segments": segments}


def run_openai(audio: Path, model: str, language: str, prompt: str | None) -> dict:
    import whisper

    engine = whisper.load_model(model)
    result = engine.transcribe(
        str(audio),
        language=None if language in ("", "auto") else language,
        initial_prompt=prompt,
    )
    segments = [
        {"start": float(s["start"]), "end": float(s["end"]), "text": s["text"].strip()}
        for s in result.get("segments", [])
    ]
    return {"text": result.get("text", "").strip(), "segments": segments}


RUNNERS = {
    "mlx-whisper": run_mlx,
    "faster-whisper": run_faster,
    "openai-whisper": run_openai,
}


# Whisper reliably hallucinates a handful of stock phrases over silence or
# background hiss. On a 20-second pause these are the whole "answer", so they
# get dropped rather than shown to the interviewer as something the candidate said.
HALLUCINATIONS = {
    "thank you.", "thanks for watching!", "thank you for watching!",
    "you", "bye.", "bye-bye.", ".", "please subscribe.",
    "subtitles by the amara.org community",
    "字幕由amara.org社区提供", "谢谢观看", "请不吝点赞 订阅 转发 打赏支持明镜与点点栏目",
}


def clean(segments: list[dict]) -> list[dict]:
    cleaned = []
    for segment in segments:
        text = segment["text"].strip()
        if not text or text.lower() in HALLUCINATIONS:
            continue
        # Collapse whisper's repetition loops ("I think I think I think ...").
        if cleaned and cleaned[-1]["text"] == text:
            cleaned[-1]["end"] = segment["end"]
            continue
        cleaned.append({**segment, "text": text})
    return cleaned


def to_srt(segments: list[dict]) -> str:
    def stamp(seconds: float) -> str:
        ms = int(round(seconds * 1000))
        h, ms = divmod(ms, 3_600_000)
        m, ms = divmod(ms, 60_000)
        s, ms = divmod(ms, 1000)
        return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"

    blocks = []
    for i, segment in enumerate(segments, start=1):
        blocks.append(
            f"{i}\n{stamp(segment['start'])} --> {stamp(segment['end'])}\n{segment['text']}\n"
        )
    return "\n".join(blocks)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("audio")
    parser.add_argument("--tier", default="live", choices=["live", "final"])
    parser.add_argument("--model", help="override the model for this tier")
    parser.add_argument("--backend", choices=list(MODELS))
    parser.add_argument("--language", default="en", help="language code, or `auto`")
    parser.add_argument("--initial-prompt", help="vocabulary hint: company, product and tool names")
    parser.add_argument("--format", default="json", choices=["json", "srt", "txt"])
    parser.add_argument("--output", help="write to this path instead of stdout")
    parser.add_argument("--offset", type=float, default=0.0, help="add this many seconds to every timestamp")
    args = parser.parse_args()

    audio = Path(args.audio).expanduser()
    if not audio.exists():
        json.dump({"ok": False, "reason": "no-audio", "path": str(audio)}, sys.stdout)
        sys.exit(1)

    backend = detect_backend(args.backend)
    if backend is None:
        json.dump({
            "ok": False,
            "reason": "no-backend",
            "hint": "No whisper backend installed. Run `mock_session.py setup`, or point "
                    "MOCK_INTERVIEW_PYTHON at a python that already has mlx-whisper or "
                    "faster-whisper.",
        }, sys.stdout)
        sys.exit(1)

    model = args.model or MODELS[backend][args.tier]
    try:
        result = RUNNERS[backend](audio, model, args.language, args.initial_prompt)
    except Exception as error:  # noqa: BLE001 — surfaced as JSON to the caller
        json.dump({
            "ok": False,
            "reason": "backend-error",
            "backend": backend,
            "model": model,
            "error": f"{type(error).__name__}: {error}",
        }, sys.stdout)
        sys.exit(1)

    segments = clean(result["segments"])
    if args.offset:
        for segment in segments:
            segment["start"] += args.offset
            segment["end"] += args.offset

    text = " ".join(s["text"] for s in segments).strip()

    if args.format == "srt":
        payload = to_srt(segments)
    elif args.format == "txt":
        payload = "\n".join(s["text"] for s in segments)
    else:
        payload = json.dumps({
            "ok": True,
            "text": text,
            "segments": segments,
            "backend": backend,
            "model": model,
            "tier": args.tier,
        }, ensure_ascii=False, indent=2)

    if args.output:
        Path(args.output).expanduser().write_text(payload)
        if args.format != "json":
            json.dump({"ok": True, "output": args.output, "segments": len(segments)}, sys.stdout)
    else:
        sys.stdout.write(payload + "\n")


if __name__ == "__main__":
    main()
