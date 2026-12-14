# Growth engine setup

Works out of the box (uses the existing `BLOGGER_TOKEN_JSON`): audit, image alt text, JSON-LD schema,
EN-UR links, internal links, Blogger page views, public-page health checks, outreach kits.

Optional integrations - each activates only when its secrets exist (Settings > Secrets and variables > Actions):

| Feature | Secrets |
|---|---|
| Telegram channel posts | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (create a bot with @BotFather, add it as channel admin) |
| Bluesky posts | `BLUESKY_HANDLE`, `BLUESKY_APP_PASSWORD` (Settings > App passwords) |
| Mastodon posts | `MASTODON_BASE_URL`, `MASTODON_TOKEN` (scope write:statuses) |
| Search Console (indexing, sitemap submit, clicks/impressions) | `GSC_SERVICE_ACCOUNT_JSON` (Google Cloud service account JSON; add its e-mail as an Owner/Full user of your property in Search Console; enable "Google Search Console API"), optional `GSC_SITE_URL` |

Facebook, LinkedIn and X need app review or paid API access, so they are not automated; the outreach kit lists them as manual steps.
Blogger's API cannot set the per-post search description, so the first paragraph (an answer-style summary) is used by Blogger as the snippet.
Manual run: Actions > Blog Growth Engine > Run workflow (leave "apply" off for a report only).
