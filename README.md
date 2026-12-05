<picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/banner-dark.svg"><img alt="Mock Interview: a 20-minute mock interview out loud, for a real company and job, with follow-ups based on what you actually said." src="docs/readme/banner-light.svg" width="100%"></picture>

<p align="center">
  <img alt="MIT licence" src="https://img.shields.io/badge/licence-MIT-0b63ce">
  <img alt="Claude Code skill" src="https://img.shields.io/badge/Claude%20Code-skill-0b63ce">
  <img alt="Also Cursor and Codex" src="https://img.shields.io/badge/also-Cursor%20·%20Codex-0b63ce">
  <img alt="macOS, offline" src="https://img.shields.io/badge/macOS-offline-ff7a00">
</p>

## 1 · What it is

**Practise your interview out loud before the one that counts. The computer asks the questions in a real voice, you answer into your microphone, and the AI interviewer follows up on what you actually said. At the end you get a transcript that [interview-analysis](https://github.com/GabrielPower1969/flowgt-interview-analysis) turns into a scored report.**

Reading a prep report silently is not the same as saying "why this company" to another voice with a microphone running. Give this skill your CV and the job ad. It researches the company, the team and what other candidates report about that company's interviews, plans 20 minutes, and then interviews you. Each answer is transcribed on your Mac in a couple of seconds, so when you say *"we improved performance by about 40%"*, the next thing you hear is *"From what to what, and who measured it?"*

<img alt="A speaker-labelled transcript: the interviewer asks about a data pipeline, the candidate claims a 40% improvement, the interviewer follows up with 'From what to what, and who measured it?'" src="docs/readme/shot-transcript.png" width="100%">

<sub>Real output of `build_transcript.py`, run on a demo session: the interviewer and the candidate are two macOS voices reading a made-up script (Alex Morgan, Example Ltd), recorded without headphones. The plain-text transcript and the timing file are in [`docs/demo/`](docs/demo/) (the repo's `.gitignore` keeps `.srt`, `.wav` and turn logs out of git, demo or not).</sub>

```
interview-prep  →  ✦ mock-interview ✦  →  interview-analysis
   study              rehearse out loud       get scored
```

## 2 · Architecture

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/architecture-dark.svg"><img alt="Architecture: before, your CV, the JD and company research become a 20-minute plan; during, mock_session.py asks questions aloud, hears and transcribes each answer, and the AI interviewer probes; after, build_transcript.py and transcribe.py write interview.srt, the candidate-only SRT and interview.meta.json." src="docs/readme/architecture-light.svg" width="100%"></picture>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/flow-dark.svg"><img alt="One mock interview: preflight, research, plan, interview, transcript, debrief." src="docs/readme/flow-light.svg" width="100%"></picture>

## 3 · Screenshots

<img alt="interview.meta.json for the demo: 37 seconds, the candidate spoke 65% of the time, 3 questions including 1 follow-up, 3 leaked question segments dropped, and a table of answer length, words and pace per question" src="docs/readme/shot-meta.png" width="100%">

<sub>The timing file from the same demo session. "Leaked" segments are the spoken questions picked up by the microphone because no headphones were used; all three were found and removed.</sub>

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/readme/stats-dark.svg"><img alt="Live transcription of a 10-second answer took 2.4 seconds, the final pass over the 38-second recording 9.1 seconds, 3 of 3 leaked questions removed, 0 files uploaded. Lines: mock_session.py 718, references 542, build_transcript.py 327, transcribe.py 245, SKILL.md 230." src="docs/readme/stats-light.svg" width="100%"></picture>

<details><summary><b>What happens, step by step</b></summary>

| Step | What it does |
|---|---|
| 1. Preflight | Picks your microphone, checks ffmpeg and Whisper, tells you to put headphones on |
| 2. Inputs | Your CV (required) and the job ad (required: there is nothing to rehearse without a target) |
| 3. Research | Company → department and team → that company's reported interviews (Glassdoor, Seek, 一亩三分地, 小红书, Blind). No reports? It walks a fallback ladder and tells you which rung it landed on, instead of inventing details |
| 4. Plan | Asks which round, who the interviewer is (optional) and which language, then shows a short plan card: the shape and the persona, never the questions |
| 5. The interview | Questions spoken aloud, you answer out loud, real follow-ups. No hints, no praise, no coaching: that all waits for the report |
| 6. Transcript | Speaker-labelled `.srt`, a candidate-only track, measured timing per question |
| 7. Debrief | Handed to `interview-analysis`, which writes the full scored HTML report. In chat you get three things: the answer that would have cost you the job, your strongest line, and what to drill next |

</details>

## 4 · Install

```bash
git clone https://github.com/GabrielPower1969/flowgt-mock-interview.git
cp -r flowgt-mock-interview-skill/skills/mock-interview ~/.claude/skills/
brew install ffmpeg
python3 ~/.claude/skills/mock-interview/scripts/mock_session.py setup     # a venv with a Whisper backend
python3 ~/.claude/skills/mock-interview/scripts/mock_session.py devices   # lists your microphones
```

Then share your CV and a job ad in Claude Code and say **"interview me for this job"** or **"模拟面试"**, or type `/mock-interview`. Cursor and the Codex CLI read [`AGENTS.md`](AGENTS.md). Already have Whisper installed? Point `MOCK_INTERVIEW_PYTHON` at that Python instead of running `setup`.

<img alt="Terminal: build_transcript.py on the demo session prints ok, the transcript paths, 3 questions, a 65% candidate share and 3 leaked question segments dropped" src="docs/readme/terminal.svg" width="100%">

| You need | Version | Why |
|---|---|---|
| macOS | Apple Silicon or Intel | `say` speaks the questions, avfoundation records the microphone |
| ffmpeg | any recent | Recording and audio cuts |
| A Whisper backend | `mlx-whisper` (Apple Silicon), `faster-whisper` or `openai-whisper` | Transcription on your machine. `setup` installs one; the models download once, before your first interview |
| Microphone permission | for your terminal app | So the recording is not silent |
| Headphones | strongly recommended | Otherwise the questions leak into the recording (they are removed, but clean audio scores better) |
| Claude Code, Cursor or Codex | any recent | The AI interviewer follows `SKILL.md` |

## 5 · The architecture in plain words

Think of it as **a radio studio doing a live interview.** The host reads each question from a script into the microphone, and the producer writes down exactly when the host was on air. Everything recorded outside those times is the guest. A quick note-taker jots down each answer so the host can ask a sharp follow-up; a careful typist transcribes the whole tape afterwards.

| Part | In plain words | Where in the code |
|---|---|---|
| The host's brief | The workflow and the rules: research first, never show the questions, never coach during the interview | [`SKILL.md`](skills/mock-interview/SKILL.md) |
| The research desk | What to look up and in what order, and what to do when the company has no reported interviews | [`references/research-brief.md`](skills/mock-interview/references/research-brief.md) |
| The running order | The 20-minute time budget and how CV × JD × reported interviews become questions | [`references/interview-plan.md`](skills/mock-interview/references/interview-plan.md) |
| The host's craft | Persona by round, when to probe, when to let a weak answer stand, how to keep time | [`references/interviewer-craft.md`](skills/mock-interview/references/interviewer-craft.md) |
| The studio desk | Records the microphone, speaks each question, logs its exact on-air window, cuts out each answer | [`scripts/mock_session.py`](skills/mock-interview/scripts/mock_session.py) |
| The note-taker and the typist | One wrapper around Whisper with two speeds: a small model between turns, the best model at the end | [`scripts/transcribe.py`](skills/mock-interview/scripts/transcribe.py) |
| The editor | Merges the script and the full transcript, removes questions that leaked into the microphone, labels the speakers, measures each answer | [`scripts/build_transcript.py`](skills/mock-interview/scripts/build_transcript.py) |
| The hand-over note | What `interview-analysis` needs and where to find it | [`references/handoff.md`](skills/mock-interview/references/handoff.md) |

**Follow one question:** the AI interviewer runs `mock_session.py ask` with *"Tell me about a data pipeline you built."* The **studio desk** speaks it through your Mac and writes down that it was on air from 0.8 s to 4.0 s. You answer. When you say you are done, `hear` cuts out your answer and the **note-taker** transcribes it in about two seconds. The interviewer reads "about 40%" and asks *"From what to what?"* At the end, `stop` writes `interview.wav`, the **typist** transcribes the whole recording, and the **editor** drops any words that fall inside the host's on-air windows or read like the known question. What is left is you, and only you.

**Why it is built this way:**
- **Exact speaker separation.** The questions are text the skill wrote, spoken in windows it timed to the millisecond. So filler-word counts in the debrief measure the candidate, not both speakers.
- **Two transcription speeds.** Follow-ups need an answer in seconds; the report needs accuracy. One small model between turns, one large model once at the end.
- **A clock that cannot drift.** Timestamps come from the byte position in the raw recording, not the wall clock, so a slow model load never shifts questions against answers.
- **Offline by design.** Your voice and your CV never leave the Mac; the only web search is about the company.

<details><summary><b>Privacy, files and the demo</b></summary>

**Privacy.** Recording, speech, transcription and report all run locally. The skill never uploads your CV, the job ad, your voice or the transcript. Your session folder holds your voice and questions built from your CV; keep it somewhere you choose.

**Layout:**

```
skills/mock-interview/
├── SKILL.md                     the workflow
├── references/                  research-brief · interview-plan · interviewer-craft · runbook · handoff
├── assets/plan-card.md          the plan shown before you start
└── scripts/
    ├── mock_session.py          devices | setup | start | ask | hear | note | status | stop
    ├── transcribe.py            local Whisper, live and final tiers
    └── build_transcript.py      turn log + full transcription → interview.srt / .txt / .candidate.srt / .meta.json
```

**The demo** in [`docs/demo/`](docs/demo/) was made on 2026-12-05 without a microphone: three questions in the macOS voice Karen and three made-up answers in the voice Daniel were joined into one recording, as if played aloud without headphones, with a turn log holding the question windows. `build_transcript.py` then ran unchanged with mlx-whisper `large-v3-turbo`. When handed `interview.candidate.srt`, the `filler_stats.py` script from interview-analysis counted um 1 and uh 1, both the candidate's.

</details>

---

<details><summary><b>中文速览</b></summary>

**一句话：** 针对一家具体公司的一个具体岗位，跟你做一场 20 分钟的真·口语模拟面试：电脑把问题念出来，你对着麦克风回答，每答完一题本地秒转写，面试官根据你真说了什么追问；结束后把转写交给 interview-analysis 出评分报告。

**怎么装：** `git clone` 后把 `skills/mock-interview` 复制到 `~/.claude/skills/`，`brew install ffmpeg`，再跑 `mock_session.py setup` 装本地 Whisper。然后发简历和 JD，说「模拟面试」。只支持 macOS，强烈建议戴耳机。

**架构一句话：** 像电台直播访谈：`mock_session.py` 念题并记下每道题精确的播出时间窗，小模型在两题之间秒转写你的回答供追问，结束后大模型重转整段录音，`build_transcript.py` 按时间窗和题目原文剔掉串音，剩下的就只有你，所以口头语统计是精确的。全部离线。

</details>

<sub>MIT · © 2026 Gabriel Chen · Christchurch, New Zealand</sub>
