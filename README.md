# EDXSO LinkedIn Commenter Discovery

Type a phrase, get the 5 most recent LinkedIn posts that use it, everyone who commented on them, and those
people ranked by how useful they are for EDXSO's school-network outreach, each with a short reason.

**Live:** https://edxso-commenter-discovery.vercel.app · one-click demo: https://edxso-commenter-discovery.vercel.app/?run

```
phrase ─► 1 input ─► 2 post discovery ─► 3 commenter extraction ─► 4 AI analysis ─► 5 ranking ─► 6 results (UI, CSV, JSON)
```

## What it does for "K12 B2B Sales" (real run, 30 Nov 2026)

| | |
|---|---|
| Posts matched by the provider | 245 (newest first) |
| Posts used | 5 most recent with at least one comment (28, 25, 25, 23, 20 Nov) |
| Comments and replies returned | 22 (LinkedIn's own counters say 27) |
| Unique people | 15, deduplicated on LinkedIn member id |
| Time on the live deployment | about 6 s end to end, recorded source |

Top of the list: an education-publishing sales manager selling to schools across a region, and the founder of
the largest EdTech job board. Bottom: SDRs asking about remote roles and a graduate commenting "#CFBR".
Full output with every post link, profile link and comment: [`runs/k12-b2b-sales.json`](runs/k12-b2b-sales.json),
[`runs/k12-b2b-sales.csv`](runs/k12-b2b-sales.csv).

## Data access, stated plainly

LinkedIn has no public API for searching posts by phrase or reading their comments, so the brief's own
feasibility note applies. This tool uses a **licensed third-party provider**: HarvestAPI's LinkedIn endpoints
(`linkedin/search-posts`, `linkedin/post-comments`, `linkedin/post`), called through
[Firecrawl Alexandria](https://docs.firecrawl.dev/features/alexandria). The app never logs in to LinkedIn,
never uses cookies or browser automation, and never touches CAPTCHAs or rate limits.

Three modes, same pipeline:

| Mode | Stage 2-3 source | Needs |
|---|---|---|
| **Recorded live run** (default) | Replays exactly what the provider returned for "K12 B2B Sales" on 30 Nov 2026 ([`data/recorded/k12-b2b-sales.json`](data/recorded/k12-b2b-sales.json)), so graders can run it without a paid key | nothing |
| **Live** | Calls the provider now for any phrase | `FIRECRAWL_API_KEY` |
| **My own post URLs** | Fetches comments for up to 5 URLs you paste (the brief's "supplied URLs" path) | `FIRECRAWL_API_KEY` |

Stages 4-6 (embeddings, LLM, ranking) always run live. The public deployment has a Firecrawl key configured
for review, so live and supplied-URL modes call the provider (and spend its credits). `GET /api/config` reports
`live_available`; a deployment without the key says so in those modes instead of failing silently.

## How ranking works

Each person's evidence is their LinkedIn headline, their comments (emails and phone numbers removed) and the
posts they commented on. Two independent signals read it, then a fixed formula fuses them:

1. **LLM rubric (65%).** Groq `openai/gpt-oss-120b` (Gemini fallback) scores 0-100 against a written rubric for
   EDXSO's target personas, extracts role, organisation and location *only when stated*, tags indicators from a
   fixed list (consultant, current or former principal, director/owner/trustee, education entrepreneur, works with
   multiple schools, access to school decision-makers, K-12 sales, ...) and writes a one- or two-sentence reason
   that cites the evidence. The rubric names known traps: "Managing Principal" is not a school principal; a job
   seeker is not a decision-maker; people who sell to schools across a region do have multi-school relationships.
2. **Embedding similarity (25%).** `gemini-embedding-001` embeds the person's own words and compares them with
   five target-persona descriptions and three non-target ones (generic tech sales, job seekers, corporate
   recruiters). The score is best-target minus best-non-target cosine, mapped from [-0.06, 0.06] to 0-100. Raw
   cosines bunched in 0.75-0.83 on the real data, so the contrast is what separates people.
3. **Engagement (10%).** Commenting on more than one of the five posts, or writing a substantive comment.

If a signal is unavailable (quota, outage) the weights are renormalised over the rest and the UI says so.
No keyword match decides a rank. Details and the calibration story: [`docs/TECHNICAL_NOTE.md`](docs/TECHNICAL_NOTE.md).

## Run it locally

```bash
python -m venv .venv && .venv/Scripts/activate     # source .venv/bin/activate on macOS/Linux
pip install -r requirements.txt uvicorn pytest
cp .env.example .env                               # add GROQ_API_KEY and GEMINI_API_KEY (both have free tiers)
python -m uvicorn api.index:app --port 8000        # UI at http://localhost:8000
```

CLI, same pipeline:

```bash
python -m discovery "K12 B2B Sales"                          # recorded source, writes runs/k12-b2b-sales.{json,csv}
python -m discovery "school leadership" --mode live          # needs FIRECRAWL_API_KEY
python -m discovery --mode supplied --url https://www.linkedin.com/posts/... --url ...
python -m pytest -q                                          # selection, completeness, dedupe, redaction, fusion
```

Deploy: `vercel deploy --prod` with `GROQ_API_KEY`, `GEMINI_API_KEY` and optionally `FIRECRAWL_API_KEY` set
as environment variables. `vercel.json` sends every route to the FastAPI app in `api/index.py`.

## Layout

```
discovery/providers.py   live provider (Firecrawl Alexandria -> HarvestAPI) and recorded replay
discovery/extract.py     stages 2-3: post selection, comment + reply flattening, dedupe, PII redaction
discovery/analyze.py     stages 4-5: embeddings, LLM rubric, score fusion
discovery/pipeline.py    stage wiring and CSV export;  discovery/__main__.py  CLI
discovery/models.py      data contracts (JSON schema in docs/schema.json)
api/index.py             FastAPI, one endpoint per stage;  public/index.html  the UI
```

API: `POST /api/posts {phrase, mode, urls?}` → `POST /api/commenters {phrase, mode, posts}` →
`POST /api/analyze {posts, commenters}`; `POST /api/export.csv` takes a run; `GET /api/config` reports which
modes are available.

## Exports and traceability

JSON holds the full run: posts (URL, author, date, snippet), and per person every comment with the post URL it
was on, whether it was a reply, and whether the post author wrote it. The CSV has one row per person with
`post_urls` and the comment texts tagged by post id.

## Limitations

- **Coverage is the provider's.** Comments LinkedIn hides from it (deleted, restricted) are missing; the UI shows
  returned versus LinkedIn-reported counts (22 vs 27 here). More than 250 comments on one post are capped.
- **"Recent" is the provider's search order.** The phrase match is LinkedIn's own search, which also matches
  posts that mention the words separately.
- **Location is rarely stated** in a headline, so it is often blank by design rather than guessed.
- **LLM scores drift between runs** by up to about 20 points even at temperature 0 with a seed; the top two and
  bottom five were stable across the runs made, the middle reorders. Averaging two LLM passes is the fix if it matters.
- **Headlines are not full profiles.** Enrichment with a licensed profile API (People Data Labs, Coresignal) is the
  next step for the top 20.

## Personal data

Stored per person: name, public profile URL, headline, redacted comment text, and the post each comment was on.
No photos, contact details or private fields. The server keeps nothing; results stay in the browser until
downloaded. Use for outreach must follow the applicable data-protection law (India's DPDP Act 2023, GDPR for EU
residents): a lawful purpose, a short retention period, and an easy opt-out in the first message.

## Compliant path to production

Keep HarvestAPI via Firecrawl (or Bright Data's LinkedIn datasets) on a paid plan with a data-processing
agreement; add LinkedIn's Community Management API for EDXSO's own company page posts; enrich the top N with a
licensed profile provider; move LLM traffic to a paid tier with no training on inputs; persist runs in Postgres
with a retention job; push qualified people to the CRM with consent status attached.
