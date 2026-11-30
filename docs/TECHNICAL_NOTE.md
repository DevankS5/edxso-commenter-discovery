# Technical note: LinkedIn commenter discovery for EDXSO

## 1. Architecture

One Python package (`discovery/`) holds the six stages; a stateless FastAPI app (`api/index.py`) exposes one
endpoint per stage, and a single HTML page drives them in order so each stage visibly finishes before the next
starts. The CLI calls the same functions. Deployed as one Vercel Python function; the page is served from
`public/`. No database: the client holds the run and exports it, which also means the server retains no
personal data.

| Stage | Code | Output |
|---|---|---|
| 1 Phrase input | UI / CLI / `PostsReq` (2-100 chars) | phrase, mode |
| 2 Post discovery | `providers.search_posts` → `extract.select_posts` | 5 `Post` (URL, author, date, snippet, reported comment count) |
| 3 Commenter extraction | `providers.comments` → `extract.extract_commenters` | `Commenter` per person, each with every `CommentEdge` (post URL, text, reply flag) |
| 4 AI analysis | `analyze.embed`, `analyze.classify` | similarity margin; role, organisation, location, indicators, LLM score, reason |
| 5 Ranking | `analyze.fuse` | 0-100 relevance, rank |
| 6 Results | UI table, `pipeline.to_csv`, JSON | traceable export |

## 2. Data retrieval

No official API offers phrase search over posts or comment retrieval (LinkedIn's open permissions are sign-in and
sharing; Community Management covers only pages you administer). The tool therefore uses a licensed provider,
HarvestAPI, through Firecrawl Alexandria's `/v2/scrape` endpoint (`{"alexandria": {provider, capability, options}}`).
Calls: `linkedin/search-posts {search, sortBy: date}`, then `linkedin/post-comments {post, sortBy: date, page}`
for each chosen post in parallel (paginated, 50 a page, capped at 5 pages), and `linkedin/post` for supplied URLs.

**Post selection.** Newest first, skipping posts with zero comments: a post without comments cannot produce a
commenter, so spending one of five slots on it would only shrink the output. On the real run this skipped two
newer zero-comment job posts.

**Completeness.** Top-level comments and their replies are both collected (a reply is a comment). Company pages
are counted but not listed, since they are not people. People are deduplicated on LinkedIn's member id, with the
canonical `/in/<slug>` URL as fallback, so one person commenting twice (Melissa C., post 5) appears once with
two traced comments. Tests assert that all 22 returned comments survive deduplication.

**Recorded mode** replays the provider's real response, trimmed of unused vendor fields, so the public demo
needs no paid key. It is labelled as such everywhere it appears.

## 3. AI / ML method

Two signals with different failure modes:

- **LLM classification.** Groq `openai/gpt-oss-120b`, JSON mode, temperature 0, fixed seed, low reasoning effort,
  batches of 15. Gemini (`gemini-flash-lite-latest`, then `gemini-flash-latest`) is the fallback, because the free
  Gemini tier has small per-model daily quotas. The rubric (in `analyze.RUBRIC`) defines the five target personas,
  score bands, a closed indicator vocabulary, a "null if not stated" rule for role, organisation and location,
  and the traps found on real data.
- **Embeddings.** `gemini-embedding-001` (768 dims). Text embedded is the person's own headline and comments only.
  Including the post context made everyone look alike (all cosines 0.76-0.83), because every post is about K-12
  sales. The score is a contrastive margin: max cosine to five persona descriptions minus max cosine to three
  non-target descriptions. This is what pushed SDRs asking about remote roles and a "#CFBR" graduate to the bottom.

## 4. Ranking logic

`relevance = 0.65·LLM + 0.25·embedding + 0.10·engagement`, renormalised over the signals that returned.
Engagement is 50 for a substantive (12+ word) comment plus 50 per extra post commented on, capped at 100. Ties break
on comment count, then name. The LLM carries most weight because it can read intent ("Interested, 20 years in
education publishing, Delhi region") that a vector cannot; the embedding keeps one model's judgement from deciding
alone and costs almost nothing.

**Calibration on the real run.** The first version ranked "Founder & Managing Principal, AYAM Strategies" first:
the word "Principal" fooled both signals. Two changes fixed it: the rubric now names the homonym, and the
embedding uses the contrastive margin. The same pass raised the education-publishing sales manager, whom the first
rubric scored 30 because it did not count people who sell to schools as having school relationships.

## 5. Limitations

Provider coverage (22 of 27 reported comments returned); headline-only evidence, so location is usually blank;
LLM score drift of up to about 20 points between runs in the middle of the list (top two and bottom five stable);
LinkedIn search matches words, not the exact phrase; recorded mode covers one phrase. Fixes, in order of value:
enrich the top 20 with a licensed profile API, average two LLM passes, add a labelled set of 50 people to measure
precision at 10.

## 6. Setup

See the README: `pip install -r requirements.txt uvicorn`, set `GROQ_API_KEY` and `GEMINI_API_KEY` (and
`FIRECRAWL_API_KEY` for live data), `python -m uvicorn api.index:app`, or `python -m discovery "K12 B2B Sales"`.
