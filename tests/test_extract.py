import asyncio

from discovery.extract import canonical_profile, extract_commenters, redact, select_posts
from discovery.providers import RecordedProvider


def recorded():
    p = RecordedProvider("K12 B2B Sales")
    posts = select_posts(asyncio.run(p.search_posts("K12 B2B Sales")))
    return posts, asyncio.run(p.comments([x.url for x in posts]))


def test_selects_five_most_recent_posts_with_comments():
    posts, _ = recorded()
    assert len(posts) == 5
    assert all(p.reported_comment_count > 0 for p in posts)
    assert [p.date for p in posts] == sorted((p.date for p in posts), reverse=True)
    assert "hireforyoudelhi" not in " ".join(p.url for p in posts)  # newer, but 0 comments


def test_every_comment_kept_and_people_deduped():
    posts, comments = recorded()
    people, stats = extract_commenters(posts, comments)
    assert stats["comments_returned"] == 22
    assert sum(len(p.comments) for p in people) == 22  # no comment lost
    assert len(people) == stats["unique_commenters"] == 15
    melissa = next(p for p in people if p.name == "Melissa C.")
    assert len(melissa.comments) == 2 and melissa.post_urls == [posts[4].url]
    chelsea = next(p for p in people if p.name.startswith("Chelsea"))
    assert all(c.is_reply and c.by_post_author for c in chelsea.comments)


def test_canonical_profile_and_redaction():
    assert canonical_profile("https://in.linkedin.com/in/Some-One/?miniProfileUrn=x") == "https://www.linkedin.com/in/some-one"
    assert redact("mail me at a.b@x.co or +91 98765 43210") == "mail me at [email removed] or [phone removed]"
    assert redact("20 years in publishing") == "20 years in publishing"
