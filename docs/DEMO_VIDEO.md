# Demo video: recording and narration (ADR-055)

The video is recorded by a script and narrated afterwards. The script clicks through the
console at a steady pace and writes `demo.webm` (1920×1080) and `scenes.md`, which lists
when each scene starts. You then record the narration below over it in Clipchamp, the
free video editor that comes with Windows 11.

## What may appear in it
- **Only the demo tenant.** The script signs in as `demo-analyst@example.com`, who sees
  nothing else. The IEEE-CIS rows must never appear: the Kaggle rules forbid publishing
  them (ADR-054). The landing page quotes only the measured figure (0.10).
- **No secrets.** The password field is masked, and no API key or token is shown.
- **Numbers only from the repo.** Everything said below comes from `lib/landing-facts.ts`,
  BENCHMARK.md and MODEL_CARD.md, or is on screen at that moment.

## Before recording (about 5 minutes)
1. Stack up, API on 8000 with `LG_DEMO_TENANT_ID` set in `.env`, dashboard on 3001.
2. Investigator on the real model (about $0.003 a minute of demo traffic; the $0.25 daily
   and $2 total caps still apply):
   `LG_LLM_PROVIDER=openai docker compose --profile workers up -d --no-build investigator`
   Switch back afterwards by running the same command without `LG_LLM_PROVIDER=openai`.
3. `./scripts/dev.ps1 demo-merchant` in its own terminal (it waits for the console switch).
4. For a clean queue, create a new demo merchant first: `demo_merchant.py setup --force`,
   set the printed `LG_DEMO_TENANT_ID` in `.env`, restart the API, then
   `seed_dashboard_users.py ... --tenant-demo <tenant>`.

## Record
```
cd backend/apps/web
node scripts/record-demo.mjs        # about 3 minutes; output in docs/design-refs/demo-video/ (git-ignored)
```
Leave the mouse and keyboard alone while it runs. If a step fails, it stops, keeps what
it recorded and prints the step; run it again.

## Narration (about 2.5 minutes, one paragraph per scene)

| Scene (see scenes.md) | Say |
|---|---|
| Landing page | "This is LedgerGuard, a payment-fraud platform I built. Every payment is scored in milliseconds, and the suspicious ones go to a human analyst with an AI-drafted explanation." |
| Sign in, start the demo traffic | "This is live. A simulated merchant is sending about two payments a second through the public API, exactly as a checkout would. Almost all are approved at once; the risky ones become cases." |
| Trigger an account-takeover attack | "Now I'll stage an account takeover: a stolen login on a new device, an unfamiliar shop, then a very large payment." |
| Case queue: the attack arrives | "Within seconds the attack shows up in the queue, highest priority first, because the engine declined it." |
| Open the case: AI summary | "The engine declined it: the amount broke a hard limit, and the summary lists every rule that fired. The AI drafted this summary, and its claims cite the evidence they came from. It is advisory only: it can never change a decision." |
| Follow a citation | "Each citation jumps to the evidence: the scores, the rules that fired, the payment itself." |
| Analyst declines | "I confirm the decline. My decision is stored as a new record, so the engine's original decision is never overwritten and everything stays auditable." |
| Scorecard | "Because the merchant is simulated, we know the truth. Here the platform's real decisions are scored against it for this session: frauds caught, and genuine customers wrongly declined. The merchant also reports the frauds back as chargebacks, the way a bank would." |
| Models | "The active model decides; a gradient-boosted challenger scores every payment in shadow. It caught more fraud but failed its latency gate, so it is not promoted." |
| Measured results, real-data check | "At 200 requests a second the median decision takes 14 milliseconds and p99 77, on a laptop. And honestly: on the public IEEE-CIS fraud dataset these features reach a PR-AUC of only 0.10, against 0.97 on synthetic data. That gap is the next thing to close." |

## Voiceover in Clipchamp
1. Open Clipchamp, create a video, and import `demo.webm`.
2. Use **Record & create → Audio** to record each paragraph separately, and place it at its scene's start time from `scenes.md`. If a scene is too long for its paragraph, split the video there and cut the gap.
3. Add captions with **Captions → Auto captions**: most LinkedIn viewers watch muted.
4. Export at 1080p.

Use a headset or USB microphone in a quiet room, and do one take per paragraph.

## Published
- 2026-12-18: silent v1 (no voice, no subtitles) as an MP4 on the GitHub Release `demo-v1`: https://github.com/ynitin2004/LedgerGuard/releases/download/demo-v1/ledgerguard-demo.mp4 (H.264, 1920x1080, 30 fps, 2 min 42 s, 8 MB; converted from `demo.webm` with the `linuxserver/ffmpeg` image). The video file is not in git.
