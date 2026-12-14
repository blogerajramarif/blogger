# Blogger Growth & Discoverability Engine

This is an additive, read-only audit workflow. It does not publish, edit, delete, reschedule, or otherwise mutate Blogger posts. Existing publishing workflows and schedules remain unchanged.

## What it does
- Reviews all live posts returned by the existing Blogger API authorisation.
- Fetches rendered article pages and checks title, meta description, canonical URL, robots directive, headings, text length, image alt text, internal/external links, and JSON-LD structured data.
- Produces topic-overlap internal-link suggestions without modifying posts.
- Generates LinkedIn, Facebook and X copy packs with each article's live URL.
- With separate OAuth authorisation, queries Search Console for page-level clicks, impressions, CTR, average position, sitemap records and URL Inspection results for up to 10 posts per daily run.
- Saves JSON, Markdown and CSV reports as a GitHub Actions artifact.

## Enable Google Search Console
Without Search Console credentials, the page audit still runs, but traffic, sitemap and index-inspection reporting are disabled.

1. Verify the exact blog URL-prefix property in Google Search Console.
2. In the Google Cloud project used by the local Blogger OAuth desktop client, enable the Google Search Console API.
3. In the local project folder, run: python growth_engine.py auth-gsc
4. Sign in with the Google account that has access to the verified Search Console property. This creates gsc-token.json.
5. Add the complete contents of gsc-token.json as the GitHub Actions repository secret GSC_TOKEN_JSON.
6. Add the exact verified property URL as GSC_SITE_URL.

The Search Console token is separate from the existing Blogger token.json; Blogger authorisation scopes are not changed.

## Reports
- YYYY-MM-DD-audit.md — readable summary and priority findings.
- YYYY-MM-DD-audit.json — full page and Search Console data.
- YYYY-MM-DD-internal-links.csv — related-post suggestions.
- YYYY-MM-DD-social-pack.csv — ready-to-edit social copy.

## Important limits
- The Blogger API does not provide a supported per-post Search Description write field. This audit reports whether a rendered description exists; it does not pretend to write one through an unsupported property.
- Search Console API does not expose Google's Links report. Backlink counts are not fabricated. Legitimate backlinks require independent editorial decisions and cannot be manufactured by a script.
- Social copy is generated, but automatic posting requires approved API/app credentials for each platform. This release does not post to social accounts.
- URL Inspection is limited to the 10 most recent live posts per daily run.
- Search Console data is delayed; the report queries a range ending three days before the run.
- GEO is not a separate ranking switch. Clear, attributable, accessible and well-structured content can help answer engines understand articles, but rankings, citations and traffic cannot be guaranteed.

## Safety
The workflow has read-only repository permission, uses a separate concurrency group, and makes no Blogger writes. The three existing publishing workflows are not edited.
