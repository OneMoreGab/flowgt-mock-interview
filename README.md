# Mock Interview — AI 模拟面试技能

**English** | [中文](#中文说明)

An open-source, **offline-first** AI skill that runs a real, spoken 20-minute mock interview against a specific company and job, then hands the recording to [interview-analysis](https://github.com/GabrielPower1969/InterviewAnalysis) for scoring.

You give it your CV and a JD. It researches the company, the department, the team, and what candidates report about that company's interviews. Then it interviews you **out loud** — the questions are spoken through your computer, you answer into your microphone, and each answer is transcribed locally between turns so the interviewer can ask genuine follow-ups instead of reading from a list.

Works with **Claude Code** (primary), and with **Cursor** and **OpenAI Codex CLI** via `AGENTS.md`.

> Nothing is uploaded. The recording, the transcription and the report all stay on your machine. This is just files — you run them with your own AI coding tool and your own subscription.

---

## Where it fits

```
interview-prep  →  ✦ mock-interview ✦  →  interview-analysis
   study              rehearse out loud       get scored
```

Reading a prep report silently is not the same as saying "why this company" to another voice with a microphone running. This skill creates that first time, cheaply, before the interview that counts.

## What happens

| | |
|---|---|
| **1. Preflight** | Picks your microphone, checks ffmpeg and whisper, tells you to put headphones on |
| **2. Inputs** | Your CV (required) and the JD (required — there is nothing to rehearse without a target) |
| **3. Research** | Company → **department and team** → **that company's reported interviews** (Glassdoor / Seek / 一亩三分地 / 小红书 / Blind). No reports for this company? It walks a documented fallback ladder and tells you which rung it landed on, instead of inventing specifics |
| **4. Plan** | A 20-minute question spine derived from CV × JD × reported interviews. You see the shape and the persona — never the questions |
| **5. The interview** | Questions spoken aloud, you answer out loud, **real follow-ups** based on what you actually said. No hints, no praise, no coaching — that all waits for the report |
| **6. Transcript** | Speaker-labelled `.srt`, a candidate-only track, and measured per-question timing |
| **7. Debrief** | Handed to `interview-analysis`, which produces the full scored HTML report |

## Why the follow-ups work

The hard part of an automated mock interview is that the model cannot hear you. This skill solves it by transcribing each answer the moment you finish it, using a small fast model, and handing the text to the interviewer before the next question. A large model then re-transcribes the whole recording at the end for the report.

So when you say *"we improved performance by about 40%"*, the next thing you hear is *"From what to what, and who measured it?"* — which is the question you actually needed to practise.

## Speaker separation is exact, not guessed

The interviewer's questions are text this skill wrote, spoken in audio windows it recorded to the millisecond. Everything else in the recording is you. That has a concrete payoff: **your filler-word count is really yours.** Transcript-only tools have to caveat that "um" counts cover both speakers; here `interview.candidate.srt` contains you and nobody else.

Timestamps come from the byte offset of the raw capture rather than the wall clock, so a slow model load or a slow start can never drift the questions out of sync with your answers.

If you run without headphones, the spoken questions leak into your microphone. The transcript builder removes them by overlap **and** by matching against the known question text, and reports how many it dropped.

## Requirements

- macOS (uses `say` for the voice and avfoundation for capture)
- `ffmpeg` — `brew install ffmpeg`
- a local whisper backend — `mlx-whisper` on Apple Silicon, `faster-whisper` elsewhere. The skill can install it, or reuse one you already have via `MOCK_INTERVIEW_PYTHON`
- microphone permission for your terminal app
- headphones (strongly recommended)

## Install

### Claude Code (primary)

```bash
git clone https://github.com/GabrielPower1969/flowgt-mock-interview-skill.git
cp -r flowgt-mock-interview-skill/skills/mock-interview ~/.claude/skills/
python3 ~/.claude/skills/mock-interview/scripts/mock_session.py setup
```

Then share your CV and a JD and say **"interview me for this job"** / **"模拟面试"** — the skill triggers on its own. Or invoke it explicitly: `/mock-interview`.

### Cursor

Cursor reads `AGENTS.md` automatically in recent versions. Otherwise: Settings → Rules → Add rule → *"For mock interview tasks, follow the instructions in `skills/mock-interview/SKILL.md` of this repo."*

### OpenAI Codex CLI

Codex reads the repo's `AGENTS.md` automatically. Clone the repo, put your CV and JD inside (or use absolute paths), and ask for a mock interview.

## Privacy

Everything runs locally: the recording, the speech, the transcription, the report. The skill never uploads your CV, the JD, your voice, or the transcript. The only network access is web research about **the company** — never about you.

Your session directory holds your voice and your CV. Keep it somewhere you choose.

## Files

```
skills/mock-interview/
├── SKILL.md                        the workflow
├── references/
│   ├── research-brief.md           what to research, and the fallback ladder
│   ├── interview-plan.md           the 20-minute budget and question derivation
│   ├── interviewer-craft.md        how to behave as the interviewer
│   ├── runbook.md                  setup, permissions, every failure mode
│   └── handoff.md                  the contract with interview-analysis
├── assets/plan-card.md             the plan shown before you start
└── scripts/
    ├── mock_session.py             recorder, voice, per-turn transcription
    ├── transcribe.py               local whisper wrapper, live + final tiers
    └── build_transcript.py         merges the turn log into the final transcript
```

## Licence

MIT

---

<a name="中文说明"></a>

# 中文说明

一个**全本地**的 AI 技能：针对某家具体公司的某个具体岗位，跟你做一场 **20 分钟的真·口语模拟面试**，全程录音，结束后把录音交给 [interview-analysis](https://github.com/GabrielPower1969/InterviewAnalysis) 出评分报告。

你给它简历和 JD。它去调研公司、部门、团队，以及**这家公司的面经**。然后**出声**面你 —— 电脑把问题念出来，你对着麦克风回答，每答完一题立刻本地转写，所以它能**针对你真的说了什么**追问，而不是照着题库往下念。

主力支持 **Claude Code**，通过 `AGENTS.md` 兼容 **Cursor** 和 **OpenAI Codex CLI**。

> 什么都不上传。录音、转写、报告全部留在你自己的电脑上。这就是一堆文件 —— 谁用谁用自己的 AI 编程工具和自己的订阅跑。

## 它在哪一环

```
interview-prep  →  ✦ mock-interview ✦  →  interview-analysis
   面试前看          面试前练（出声）          面试后复盘
```

默读一份准备报告，和对着另一个声音、开着麦克风说出「你为什么想来我们公司」，完全是两回事。这个技能就是让你在真正要命的那一场之前，先把这个「第一次」用掉。

## 流程

| | |
|---|---|
| **1. 起飞前检查** | 选麦克风、检查 ffmpeg 和 whisper、提醒你戴耳机 |
| **2. 输入** | 简历（必需）+ JD（必需 —— 没有目标岗位就没什么好练的） |
| **3. 调研** | 公司 → **部门和团队** → **这家公司的面经**（Glassdoor / Seek / 一亩三分地 / 小红书 / Blind）。查不到面经？它按一套写死的降级阶梯往下找，并且**告诉你降到了哪一级**，而不是编一个「据说他们爱问分布式」出来 |
| **4. 计划** | 用 简历 × JD × 面经 排出 20 分钟的题目骨架。你能看到节奏和面试官人设 —— 但看不到题 |
| **5. 面试** | 题目念出来，你出声答，**根据你真的说了什么追问**。全程没有提示、没有夸奖、没有点评 —— 那些全留到报告里 |
| **6. 转写** | 带说话人标注的 `.srt`、一份只含你的音轨、以及逐题实测时长 |
| **7. 复盘** | 交给 `interview-analysis`，出完整的评分 HTML 报告 |

## 追问是怎么做到的

自动模拟面试最难的一点是：模型听不见你。这个技能的解法是每答完一题就用小模型秒转写，把文字交给面试官，再出下一题；整场结束后再用大模型把完整录音重转一遍供报告使用。

所以当你说「我们把性能提升了大概 40%」，你下一句听到的是「从多少到多少？谁测的？」—— 这才是你真正需要练的那道题。

## 说话人分离是精确的，不是猜的

面试官的问题是这个技能自己写的文字，念出来的音频窗口被精确到毫秒地记了下来。录音里剩下的全是你。这带来一个实打实的好处：**口头语统计算的真的是你。** 只有转写稿的工具必须加一句「um 的计数包含双方」；这里 `interview.candidate.srt` 里只有你一个人。

时间戳取自裸音频的字节偏移而不是墙上时钟，所以模型加载慢、启动慢，都不可能让问题和回答对不上。

如果你不戴耳机，念出来的问题会串进麦克风。转写脚本会用**时间重叠**加**跟已知问题原文做相似度比对**两种方式把它剔掉，并告诉你剔了几条。

## 环境要求

- macOS（用 `say` 发声，用 avfoundation 录音）
- `ffmpeg` —— `brew install ffmpeg`
- 本地 whisper：Apple Silicon 用 `mlx-whisper`，其他用 `faster-whisper`。技能可以帮你装，也可以用 `MOCK_INTERVIEW_PYTHON` 复用你已有的
- 终端 App 的麦克风权限
- 耳机（强烈建议）

## 安装

```bash
git clone https://github.com/GabrielPower1969/flowgt-mock-interview-skill.git
cp -r flowgt-mock-interview-skill/skills/mock-interview ~/.claude/skills/
python3 ~/.claude/skills/mock-interview/scripts/mock_session.py setup
```

然后把简历和 JD 发给它，说一句**「模拟面试」**或**「面试我」**就会自动触发；也可以直接 `/mock-interview`。

## 隐私

录音、发声、转写、出报告，全部在本地跑。技能不会上传你的简历、JD、声音或转写稿。唯一的联网是去查**公司**的资料 —— 从来不查你。

session 目录里存着你的声音和从简历生成的题目，放在你自己选的地方。

## 许可

MIT
