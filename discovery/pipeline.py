"""The six stages wired together, plus CSV/JSON export. Used by the API, the UI and the CLI."""

import csv
import io
import uuid
from datetime import datetime, timezone

from .analyze import analyze
from .extract import extract_commenters, select_posts, to_post
from .models import Commenter, Post, RunResult
from .providers import ProviderError, get_provider

MAX_SUPPLIED_URLS = 5


async def discover_posts(phrase: str, mode: str, urls: list[str] | None = None) -> tuple[list[Post], str]:
    if mode == "supplied":
        urls = [u.strip() for u in (urls or []) if u.strip()][:MAX_SUPPLIED_URLS]
        if not urls:
            raise ProviderError("Supplied-URL mode needs at least one LinkedIn post URL.")
        provider = get_provider("live", phrase)
        return [to_post(e) for e in await provider.get_posts(urls)], provider.name
    provider = get_provider(mode, phrase)
    return select_posts(await provider.search_posts(phrase)), provider.name


async def find_commenters(phrase: str, mode: str, posts: list[Post]) -> tuple[list[Commenter], dict]:
    provider = get_provider("live" if mode == "supplied" else mode, phrase)
    return extract_commenters(posts, await provider.comments([p.url for p in posts]))


async def run(phrase: str, mode: str = "recorded", urls: list[str] | None = None) -> RunResult:
    posts, provider = await discover_posts(phrase, mode, urls)
    commenters, stats = await find_commenters(phrase, mode, posts)
    ranked, method = await analyze(commenters, posts)
    return RunResult(run_id=uuid.uuid4().hex[:12], phrase=phrase, mode=mode, provider=provider,
                     created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
                     posts=posts, commenters=ranked, stats=stats, method=method)


CSV_FIELDS = ["rank", "relevance_score", "name", "profile_url", "headline", "current_role", "organisation",
              "location", "indicators", "explanation", "llm_score", "embedding_score", "engagement_score",
              "comment_count", "post_urls", "comments"]


def to_csv(result: RunResult) -> str:
    """One row per person; post_urls and comments carry the post-to-commenter trace."""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=CSV_FIELDS)
    w.writeheader()
    for c in result.commenters:
        w.writerow({
            "rank": c.rank, "relevance_score": c.relevance_score, "name": c.name, "profile_url": c.profile_url,
            "headline": c.headline, "current_role": c.analysis.current_role, "organisation": c.analysis.organisation,
            "location": c.analysis.location, "indicators": "; ".join(c.analysis.indicators),
            "explanation": c.analysis.explanation, "llm_score": c.score_breakdown.get("llm"),
            "embedding_score": c.score_breakdown.get("embedding"), "engagement_score": c.score_breakdown.get("engagement"),
            "comment_count": len(c.comments), "post_urls": " ; ".join(c.post_urls),
            "comments": " || ".join(f"[{e.post_url.split('activity-')[-1][:19]}] {e.text}" for e in c.comments),
        })
    return buf.getvalue()
