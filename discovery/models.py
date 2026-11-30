"""Data contracts shared by the pipeline, the API and the exports."""

from pydantic import BaseModel, Field, computed_field


class Post(BaseModel):
    post_id: str
    url: str
    author_name: str | None = None
    author_url: str | None = None
    author_headline: str | None = None
    date: str | None = None  # ISO 8601, as reported by the provider
    snippet: str = ""
    reported_comment_count: int = 0  # LinkedIn's own counter, includes deleted/hidden comments


class CommentEdge(BaseModel):
    """One comment by one person on one post: the traceability link."""

    post_url: str
    comment_url: str | None = None
    text: str  # PII-redacted
    created_at: str | None = None
    is_reply: bool = False
    by_post_author: bool = False


class Commenter(BaseModel):
    member_id: str  # provider's stable LinkedIn member id, the dedupe key
    name: str
    profile_url: str  # canonical https://www.linkedin.com/in/<slug>
    headline: str | None = None
    comments: list[CommentEdge]

    @computed_field
    @property
    def post_urls(self) -> list[str]:
        return list(dict.fromkeys(c.post_url for c in self.comments))


class Analysis(BaseModel):
    current_role: str | None = None
    organisation: str | None = None
    location: str | None = None
    indicators: list[str] = Field(default_factory=list)
    llm_score: float | None = None  # 0-100, None when no LLM answered
    explanation: str = ""


class RankedCommenter(Commenter):
    rank: int
    relevance_score: float  # 0-100
    embedding_similarity: float | None = None  # cosine margin: best persona minus best non-target anchor
    score_breakdown: dict[str, float | None]
    analysis: Analysis


class RunResult(BaseModel):
    run_id: str
    phrase: str
    mode: str  # live | recorded | supplied
    provider: str
    created_at: str
    posts: list[Post]
    commenters: list[RankedCommenter]
    stats: dict
    method: dict
