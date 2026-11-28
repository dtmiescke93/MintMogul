# Flashloop in Goldloop (premium video engine)

Flashloop is connected to your Claude app as an MCP connector (account dtmiescke@...). It can make AI video
(Kling, Seedance), images, voiceovers, music, and finished "Faceless Studio" Shorts (what-if, explained 3D,
stick stories, block stories, dozens of styles), plus a free editor that joins clips with captions and music.

**Status today:** the account has 0 credits and no plan, so Flashloop can't generate anything yet. Goldloop
keeps making videos with its own free studio (calm sounds, comedy, explainers, Wigglebee Kids read-alongs).

## When to turn it on
Goldloop's money rule: paid AI is bought only from real revenue (the AI share, `ai_reinvest_pct`, default 20%).
When the treasury shows real sales, buy a small Flashloop credit pack and switch on the daily job below.
Check prices first with Flashloop's own estimate tool; a voiced 60 s Short costs voiceover credits only in
Faceless Studio (the frames are drawn in code).

## The daily job (a Claude scheduled task)
Ask Claude: "Create a scheduled task, daily at 10:12 my time, with this prompt", and paste:

> Use the Flashloop connector. Check flashloop_get_credits; if the balance doesn't cover one voiced Short
> (flashloop_estimate_cost), stop and say so. Otherwise make ONE 9:16 Short with /faceless-studio for the
> Goldloop "Five Things" explainer channel: style `explained-3d` (or `stick-story` for true-history topics).
> Topic: the top idea in my repo's latest scan, knowledge/scans/<today>.md, "Trends we can start" or
> "strongest money signals"; never a real person, brand or copyrighted character; family-safe.
> When it's finished, give me the Faceless Studio link and the download link. Don't post it anywhere:
> I approve and post it myself (or it goes through Goldloop's approval queue).

Kids content: Flashloop's toy-like styles (`brick-toy`, `pastel-clay`, `knit-sky`) suit Wigglebee Kids, but any
video for children must be marked "made for kids" on YouTube and must never ask children to buy anything.

## What stays free without Flashloop
- Calm-sound long videos, comedy and explainer shorts, kids read-alongs: Goldloop's own studio (ffmpeg + code).
- Voices: none yet in the free studio (captions + original music); Flashloop or a free TTS tool from the
  tool hunter would add narration.
