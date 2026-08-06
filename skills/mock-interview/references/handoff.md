# Handing off to interview-analysis

The mock interview produces exactly what `interview-analysis` consumes, so the
handoff is a normal invocation of that skill — not a special path.

## What to pass

| input | file | notes |
|---|---|---|
| transcript | `<session>/interview.srt` | required. Speaker-labelled and timestamped. |
| audio | `<session>/interview.wav` | enables the report's click-to-play timestamps |
| CV | wherever the user's is | required by interview-analysis |
| JD | the one used to build the plan | makes the fit analysis real |
| candidate-only transcript | `<session>/interview.candidate.srt` | for exact filler counts |
| timing data | `<session>/interview.meta.json` | per-question durations and pace |

## What to tell it

Say these three things explicitly, because they change how it should read the
material:

**1. This was a mock interview, not a real one.** The stakes were lower and the
candidate knew it. Nerves, tangents and thin answers should be read as *what to
fix before the real round*, not as a verdict on the candidate. The tone should
be a coach's, not a hiring committee's.

**2. Speaker separation is exact, so the filler counts can be too.**
`interview-analysis` normally warns that disfluency counts cover both speakers,
because it cannot reliably split them. Here it can:
`interview.candidate.srt` contains the candidate and nobody else. Point its
`filler_stats.py` at that file and drop the caveat from the report:

```bash
python3 <interview-analysis>/scripts/filler_stats.py <session>/interview.candidate.srt
```

**3. Timing per question is measured, not estimated.**
`interview.meta.json` carries, for every exchange: the question as asked, when
it was asked, how long the candidate actually spoke (talk time, not the gap
between questions), word count, and words per minute. Use it for concrete
targets — *"your self-introduction ran 3:10; the target is 90 seconds"* — which
is far more actionable than "you talked too long". `candidate_share_percent`
gives the overall talk balance.

## The interviewer's own notes

You ran the interview. You know things the transcript does not show: where the
candidate hesitated before answering, which probe they dodged, the moment they
recovered. Write those observations down and pass them to `interview-analysis`
alongside the files — they are the closest thing to a real interviewer's
scorecard, and no transcript analysis can reconstruct them.

Be specific and cite the timestamp: *"at 08:20 they went quiet for about six
seconds before answering the ownership question, then answered with 'we' three
times"* is usable. "Seemed nervous" is not.

## Naming and location

Keep the session directory together — audio, transcript and report in one place,
as `interview-analysis` expects when audio sync is on. Name the report
`模拟面试分析报告_<Company>_<Role>_<YYYY-MM-DD>.html` so it sorts alongside the
real-interview reports but is never mistaken for one.

## Running it again

The point of a mock is the second attempt. When the user comes back:

- Reuse the research and the plan — rebuild only what the JD changed.
- **Change the question wording**, and change which gap you probe. Re-asking the
  identical questions measures memorisation.
- Use a new session directory so both recordings survive, and compare against
  the previous `interview.meta.json`: self-introduction length, filler rate,
  talk share, and whether the answer that cost them the job last time now holds
  up. That delta is the most motivating thing this skill produces.
