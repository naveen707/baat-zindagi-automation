# 🤖 बात ज़िंदगी की — Instagram Auto-Poster

**A fully automatic Instagram page, at ₹0 cost.**
Every day this project designs and publishes **6 Hindi quote posts** to
[@baatzindgiki.official](https://www.instagram.com/baatzindgiki.official/) — no manual work,
no Metricool, no paid subscription.

<p align="center">
  <img src="docs/sample-post.jpg" width="360" alt="Sample auto-generated post">
</p>

Made by **Naveen Saini**.

---

## 🗓️ Daily schedule (IST)

| Time | Topic |
|---|---|
| 7:30 AM | हौसला — motivation |
| 1:30 PM | रिश्तों की कदर — family |
| 5:00 PM | 🎬 आज की कहानी — a new 40–45 s cartoon story video (Reel + Instagram Story) |
| 7:30 PM | दिल की बात — shayari |
| 6:00 AM | ॥ शुभ प्रभात ॥ — good morning + devotional thought |
| 9:00 AM | हौसला — motivation |
| 12:00 PM | ज़िंदगी का सबक — life lessons |
| 3:00 PM | रिश्तों की कदर — respect for parents, siblings & family |
| 6:00 PM | दिल की बात — shayari |
| 9:00 PM | ॥ शुभ रात्रि ॥ — good night + devotional thought |

## ⚙️ How it works

```
cron-job.org ──(exact time)──► GitHub Actions
                                   │
        1. pick the next quote for the slot   (content/bank.json)
        2. generate an AI background          (Pollinations, free)
        3. design the post in Hindi           (Python + Pillow + Mukta font)
        4. host the image publicly            (throwaway `media` branch)
        5. publish via Instagram Graph API    (official Meta API)
        6. record the slot so it never posts twice
```

- **Official API only** — Meta Instagram Graph API through a Facebook Page token.
- **Free AI backgrounds** matched to each quote, with a plain-gradient fallback so a post never fails.
- **Duplicate-safe** — each slot is claimed in `content/post-slots.json` before publishing.
- **Account guard** — every run checks the token belongs to the expected account and refuses any other.
- **Weekly token renewal + health check** — GitHub emails the owner if anything breaks.
- **Secrets stay secret** — all tokens live in encrypted GitHub Secrets and are masked in logs.

### Why cron-job.org?
GitHub's built-in scheduler often runs late or skips runs on the free tier. A free external
trigger (cron-job.org) calls the workflow's `workflow_dispatch` API at the exact minute; GitHub's
own schedule stays on as a backup, and the slot ledger stops double posts.

## 📁 Project structure

| Path | What it is |
|---|---|
| `.github/workflows/daily-post.yml` | Designs and publishes a post for a slot |
| `.github/workflows/token-setup.yml` | One-time: turns a short-lived token into a permanent Page token |
| `.github/workflows/token-refresh.yml` | Weekly token renewal + health check |
| `scripts/autopost.py` | Picks the quote, fetches the background, renders the Hindi design |
| `scripts/ig_publisher.py` | Instagram Graph API publishing, token handling, safety checks |
| `scripts/daily_story.py` | Writes and checks a new story every day, then makes the video |
| `scripts/story_video.py` · `story_draw.py` | Voice, captions, music and the vector characters, places and acting |
| `content/stories.json` | Hand-written stories, used when no AI story passes the checks |
| `content/bank.json` | 150 original Hindi quotes with matching image prompts |
| `assets/fonts/` | Mukta & Rozha One (SIL Open Font License) |

## 🚀 Use it for your own page

1. Fork this repo (keep it public so Instagram can fetch the images).
2. Create a Meta app with the **Instagram API** use case; link your Instagram professional account to a Facebook Page.
3. Add repo **variables** `META_APP_ID`, `PUBLISH_ENABLED=false` and **secrets** `META_APP_SECRET`,
   `FB_USER_TOKEN` (from Graph API Explorer) and `GH_PAT` (fine-grained, this repo, Secrets + Variables: read/write).
4. Change `EXPECTED_IG_USERNAME` in the workflows to your account.
5. Run **Token setup**, then **Daily Instagram post** in `dry-run` mode to test.
6. Set `PUBLISH_ENABLED=true` and point a cron-job.org job at the `workflow_dispatch` API.
7. Write your own quotes in `content/bank.json` — please don't reuse ours (see license below).

## 📜 License

- **Code** — [MIT](LICENSE) © 2026 Naveen Saini. Use it freely; keep the copyright notice.
- **Quotes, captions & designs** — [CC BY-NC 4.0](content/LICENSE-CONTENT.md): credit
  *बात ज़िंदगी की / @baatzindgiki.official* and no commercial use without permission.
- **Fonts** — SIL Open Font License (see `assets/fonts/`).

---

⭐ If this helped you, star the repo and follow [@baatzindgiki.official](https://www.instagram.com/baatzindgiki.official/) 🙏
