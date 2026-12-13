# Blogger cloud publishing setup

This is a cloud deployment copy. Keep your Windows installation and its local credentials separate.

## Required GitHub Actions secrets

In the private repository, open **Settings → Secrets and variables → Actions → New repository secret** and add:

- `BLOGGER_TOKEN_JSON`: the complete contents of your existing local `token.json` file. Do not paste it into an issue, commit, chat, or ordinary repository file.
- `GEMINI_API_KEY`: your Gemini API key.
- `GROQ_API_KEY`: optional; leave it unset if you do not use Groq.

The workflows create `token.json` only on the temporary GitHub Actions runner. `.gitignore` excludes it from commits.

## Schedules

- World and environment news: every four hours (UTC schedule).
- E&B healthcare article: scheduled at 03:29 UTC on every other calendar day of the month (`*/2`). The agent also enforces a minimum 2-day gap using `state.json`; GitHub may delay scheduled starts.
- Both workflows can also be started manually from the repository's **Actions** tab.

## Safety and current limitations

- Sensitive news is kept as a Blogger draft by the existing agent.
- `state.json` is committed after successful runs so duplicate checks and E&B interval history survive disposable runners.
- E&B articles currently embed a fixed, remotely hosted Unsplash hero image in the post HTML; it is not generated per article. World/environment news posts do not yet receive topic-specific thumbnail images. Automated image generation is disabled, and no image-upload/hosting pipeline has been implemented or tested.
- The existing agent's source verification and content quality checks are not a substitute for editorial review. Check early posts and workflow logs before relying on unattended publication.
