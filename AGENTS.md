# Agent Instructions (Cursor / OpenAI Codex / other AI coding tools)

This repository contains **mock-interview**, an offline, spoken mock-interview
skill authored for Claude Code but usable by any capable AI coding agent.

## When the user asks for a mock interview / 模拟面试 / 面试我 / "quiz me for this job"

Follow the instructions in **`skills/mock-interview/SKILL.md`** exactly. In short:

1. **Preflight.** `python3 skills/mock-interview/scripts/mock_session.py devices`
   to list microphones and confirm ffmpeg. Confirm a whisper backend is
   installed (`mock_session.py setup`, or reuse an existing one via
   `MOCK_INTERVIEW_PYTHON`). Tell the user to wear headphones. Do all model
   downloads **before** the interview starts.
2. **Collect inputs**: CV (required) and JD (required). Reuse an existing
   `interview-prep` report if the user has one.
3. **Research** per `skills/mock-interview/references/research-brief.md`:
   company → department and team → that company's reported interview
   experiences → the people. If the company has no reported interviews, walk the
   documented fallback ladder and state which rung you used. Never invent a fact
   about the company.
4. **Plan** a 20-minute spine per `references/interview-plan.md` and show the
   user a plan card (`assets/plan-card.md`) — the shape and the persona, never
   the question wording. Before starting, always ask **which round this is**,
   **who the interviewer is** (optional — the JD often names them), and **which
   language** to interview and debrief in.
5. **Run the interview** per `references/interviewer-craft.md`, looping:
   `ask` → wait for the user to finish speaking → `hear` → follow up on what
   they actually said → repeat. Check `status` every few turns; close at 20 ± 2
   minutes; `stop` at the end.
6. **Build the transcript**:
   `python3 skills/mock-interview/scripts/build_transcript.py --dir <session> --initial-prompt "<company, product and tool names>"`
7. **Hand off** per `references/handoff.md`: invoke the **interview-analysis**
   skill with `interview.srt`, `interview.wav`, the CV, the JD,
   `interview.candidate.srt` (for exact filler counts) and
   `interview.meta.json` (for measured per-question timing) — plus your own
   timestamped notes on what you observed while interviewing.

`references/runbook.md` has every failure mode and its fix.

## Hard rules

- **Offline only**: never send the CV, JD, audio, or transcript to any external
  service. Web research covers the company, never the candidate.
- **No coaching during the interview.** No hints, no praise, no corrections, no
  explaining what you were looking for. Stay in the interviewer persona until
  `stop` runs, then say explicitly that you are out of character. All coaching
  goes in the report.
- **Never reveal the questions in advance**, including in the plan card.
- **Always `hear` before following up.** Firing pre-written questions without
  listening to the answers removes most of this skill's value.
- **Never fabricate an answer the candidate did not give.** If transcription
  fails, ask them to repeat or to type a one-line gist, and say so in the report.
- Keep the candidate's contact details out of every generated file.
