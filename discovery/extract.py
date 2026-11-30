"""Stages 2-3: pick 5 posts, flatten comments and replies into people, dedupe, redact PII."""

import re
from urllib.parse import urlsplit

from .models import CommentEdge, Commenter, Post

EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE = re.compile(r"(?<!\w)\+?\d[\d\s().-]{8,}\d(?!\w)")


def redact(text: str | None) -> str:
    """Comments are kept for traceability, but contact details nobody asked for are not."""
    return PHONE.sub("[phone removed]", EMAIL.sub("[email removed]", text or "")).strip()


def canonical_profile(url: str | None) -> str | None:
    """https://www.linkedin.com/in/<slug>, without query, locale prefix or trailing slash."""
    if not url:
        return None
    parts = [p for p in urlsplit(url).path.split("/") if p]
    if len(parts) >= 2 and parts[0] in ("in", "company"):
        return f"https://www.linkedin.com/{parts[0]}/{parts[1].lower()}"
    return url.split("?")[0].rstrip("/")


def to_post(el: dict) -> Post:
    author = el.get("author") or {}
    return Post(
        post_id=str(el.get("id") or el.get("entityId") or el["linkedinUrl"]),
        url=el["linkedinUrl"].split("?")[0],
        author_name=author.get("name"),
        author_url=canonical_profile(author.get("linkedinUrl")),
        author_headline=author.get("info"),
        date=(el.get("postedAt") or {}).get("date"),
        snippet=" ".join((el.get("content") or "").split())[:280],
        reported_comment_count=(el.get("engagement") or {}).get("comments") or 0,
    )


def select_posts(elements: list[dict], n: int = 5) -> list[Post]:
    """The n most recent posts that have at least one comment.

    The provider already matched the phrase. A post with zero comments cannot yield a commenter,
    so taking it would spend one of the five slots on nothing; that skip is the only filter.
    """
    usable = [e for e in elements if e.get("linkedinUrl") and (e.get("engagement") or {}).get("comments", 0) > 0]
    usable.sort(key=lambda e: (e.get("postedAt") or {}).get("date") or "", reverse=True)
    return [to_post(e) for e in usable[:n]]


def _flatten(rows: list[dict]):
    for row in rows:
        yield row, False
        for reply in row.get("replies") or []:
            yield reply, True


def extract_commenters(posts: list[Post], comments_by_post: dict[str, list[dict]]) -> tuple[list[Commenter], dict]:
    people: dict[str, Commenter] = {}
    skipped_non_person = 0
    total = 0
    for post in posts:
        for row, is_reply in _flatten(comments_by_post.get(post.url, [])):
            total += 1
            actor = row.get("actor") or {}
            profile = canonical_profile(actor.get("linkedinUrl"))
            if actor.get("type", "profile") != "profile" or not profile or "/in/" not in profile:
                skipped_non_person += 1  # company pages comment too; they are not people
                continue
            key = actor.get("id") or profile  # member id survives slug changes; URL is the fallback
            person = people.get(key)
            if person is None:
                person = people[key] = Commenter(
                    member_id=key, name=actor.get("name") or "", profile_url=profile,
                    headline=actor.get("position"), comments=[],
                )
            person.comments.append(CommentEdge(
                post_url=post.url,
                comment_url=row.get("linkedinUrl"),
                text=redact(row.get("commentary")),
                created_at=row.get("createdAt"),
                is_reply=is_reply,
                by_post_author=bool(actor.get("author")),
            ))
    stats = {
        "comments_returned": total,
        "comments_reported_by_linkedin": sum(p.reported_comment_count for p in posts),
        "unique_commenters": len(people),
        "skipped_non_person_comments": skipped_non_person,
        "commenters_on_multiple_posts": sum(len(c.post_urls) > 1 for c in people.values()),
    }
    return list(people.values()), stats
