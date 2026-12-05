# Instagram auto-poster: @baatzindgiki.official

Posts one item a day at **09:00 AM IST** from `content/queue.json`, using the Meta app
**Account Automation** (App ID `2650369898761110`) and the Instagram Graph API. It runs on
GitHub Actions' free tier and uses no third-party services or packages.

**Safety built in**
- Every run checks the token's account is `@baatzindgiki.official`. It aborts for any other account and always blocks `@xpertwebcoder`.
- **Dry run is the default.** Nothing goes live until you set the repo variable `PUBLISH_ENABLED=true`.
- Tokens live only in GitHub encrypted secrets. Renewed tokens are masked in logs and written back with `gh secret set`.
- Requests are signed with `appsecret_proof` when the app secret is present.

## One-time setup

1. **Create a repo** (public, so Instagram can fetch images from `raw.githubusercontent.com`.
   If you want a private repo, host the media somewhere public and set `MEDIA_BASE_URL`, or use full `url` fields in the queue.)
   Push this folder to it.
2. **Repo → Settings → Secrets and variables → Actions**

   | Kind | Name | Value |
   |---|---|---|
   | Variable | `META_APP_ID` | `2650369898761110` |
   | Secret | `META_APP_SECRET` | Meta app → App settings → Basic → App secret |
   | Secret | `FB_USER_TOKEN` | Token from Graph API Explorer (short-lived is fine) |
   | Secret | `GH_PAT` | Fine-grained PAT for **this repo only**: *Secrets: Read and write*, *Variables: Read and write* |
   | Variable | `PUBLISH_ENABLED` | `false` for now |

3. **Actions → "Token setup (run once)" → Run workflow.** It exchanges the token for a
   60-day one, finds the Page linked to @baatzindgiki.official, and saves `IG_PAGE_TOKEN` + `IG_USER_ID`.
4. **Actions → "Daily Instagram post" → Run workflow → mode `dry-run`.** This uploads the next queued
   item to Instagram as an *unpublished* container and stops before publishing, so nothing appears on the profile.
5. When you're happy, set `PUBLISH_ENABLED=true`. From then on the 09:00 IST schedule posts for real.

## Daily use

Add items to `content/queue.json` (first item posts next; posted items move to `content/posted.json`):

```json
[
  {"type": "image", "file": "content/media/day1.jpg", "caption": "Caption #hashtag"},
  {"type": "reel",  "url": "https://example.com/clip.mp4", "caption": "Reel caption"}
]
```

Images must be JPEG; captions can be up to 2,200 characters. If the queue is empty the run does nothing.

## Token renewal

"Token health + renewal" runs every Monday. It refreshes the long-lived user token, re-derives the
Page token and checks permissions. If the token was revoked (for example after a Facebook password
change), the run fails and GitHub emails you. Then generate a new Explorer token, update `FB_USER_TOKEN`,
and rerun "Token setup".

## Notes

- GitHub can start scheduled runs 5–30 minutes late at busy times.
- GitHub pauses scheduled workflows in a repo with no activity for 60 days. The daily commit after each live post keeps it active.
- The app can stay in **Development mode**: as app admin you can publish to your own account without App Review.
