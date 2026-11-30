"""Stages 4-5: embedding similarity + LLM rubric classification, fused into one ranked list.

Two independent signals, so neither keyword luck nor one model's mood decides a rank:
- Embeddings (Gemini) measure how close a person's headline and comments sit to five written
  descriptions of EDXSO's target personas. Cheap, deterministic, no reading of intent.
- An LLM (Groq gpt-oss-120b, Gemini as fallback) reads the same evidence against a written rubric,
  extracts role / organisation / location only when stated, tags school-ecosystem indicators and
  explains the score in one or two sentences that cite the evidence.
"""

import asyncio
import json
import math
import os

import httpx

from .models import Analysis, Commenter, Post, RankedCommenter

PERSONAS = [
    "Independent school education consultant or advisor who works with many K-12 schools on academics, admissions, compliance or growth.",
    "Former school principal, headmaster or vice principal now advising, training or mentoring other schools.",
    "School director, owner, founder or trustee of a K-12 school or a chain of schools, responsible for purchasing decisions.",
    "Education entrepreneur or edtech founder whose company partners with or sells to K-12 schools and school groups.",
    "School network professional, academic coordinator or K-12 partnerships manager with relationships with principals and school decision-makers across many schools.",
]
NON_TARGETS = [  # contrast anchors: similarity to these is subtracted
    "Generic B2B SaaS or tech sales representative with no connection to schools or education.",
    "Job seeker or recent graduate asking about open roles in any industry.",
    "Corporate recruiter or HR professional hiring for non-education companies.",
]
INDICATORS = [
    "education consultant / advisor", "current or former principal", "school director / owner / trustee",
    "education entrepreneur", "school network / chain professional", "works with multiple schools",
    "access to school decision-makers", "K-12 sales or partnerships", "teacher / educator", "edtech professional",
]
WEIGHTS = {"llm": 0.65, "embedding": 0.25, "engagement": 0.1}
# Margin = best persona cosine - best non-target cosine. Gemini cosines bunch in 0.75-0.83, so the
# raw value barely separates people; the margin does. Band calibrated on the recorded run.
EMB_FLOOR, EMB_CEIL = -0.06, 0.06

RUBRIC = f"""You rank LinkedIn commenters for EDXSO, a company that reaches K-12 schools through
people who influence many schools. Target people: school/education consultants and advisors; current
or former principals, school directors, owners and trustees; education entrepreneurs; school network
professionals; people who work with multiple schools or have relationships with school decision-makers.

Use ONLY the evidence given for each person (headline, their comments, the posts they commented on).
Never invent an employer, title or location: use null when it is not stated. A job seeker is not a
decision-maker unless their stated experience says so. People who sell TO schools across a region
(publishing, edtech, school services) have relationships with many principals: score them by seniority
and years. "Principal" in a consulting or engineering title (Managing Principal, Principal Engineer) is
NOT a school principal, and a founder is an education entrepreneur only if the stated business serves
education.

Score 0-100: 85-100 direct influence over many schools or school purchasing; 60-84 clear school-ecosystem
role with some multi-school reach; 35-59 education-adjacent (single-school teacher, edtech staff, junior
K-12 sales); 10-34 weak or indirect link; 0-9 no link or no usable evidence.

indicators: zero or more of exactly these strings: {json.dumps(INDICATORS)}.
explanation: at most two sentences, quoting or naming the evidence used.

Answer with JSON only: {{"people": [{{"id": str, "current_role": str|null, "organisation": str|null,
"location": str|null, "indicators": [str], "score": int, "explanation": str}}]}}"""


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def own_text(c: Commenter) -> str:
    """What the person said about themselves, without the posts' text, which would make everyone look alike."""
    return f"{c.headline or ''}. " + " ".join(e.text for e in c.comments if not e.by_post_author)[:1000]


def evidence(c: Commenter, posts_by_url: dict[str, Post]) -> str:
    comments = " | ".join(f'"{e.text}"' for e in c.comments if e.text)[:1200]
    on = "; ".join(f"{posts_by_url[u].author_name}: {posts_by_url[u].snippet[:120]}" for u in c.post_urls if u in posts_by_url)
    return f"Headline: {c.headline or 'none'}\nComments: {comments or 'none'}\nCommented on: {on}"


# ---------- embeddings ----------

async def embed(texts: list[str]) -> list[list[float]]:
    model = _env("GEMINI_EMBED_MODEL", "gemini-embedding-001")
    body = {"requests": [{"model": f"models/{model}", "content": {"parts": [{"text": t}]},
                          "taskType": "SEMANTIC_SIMILARITY", "outputDimensionality": 768} for t in texts]}
    async with httpx.AsyncClient(timeout=60) as c:
        r = await c.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:batchEmbedContents",
                         headers={"x-goog-api-key": _env("GEMINI_API_KEY")}, json=body)
    r.raise_for_status()
    return [e["values"] for e in r.json()["embeddings"]]


def cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    return dot / (math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b)) or 1)


def scale_similarity(cos: float) -> float:
    return round(100 * min(1, max(0, (cos - EMB_FLOOR) / (EMB_CEIL - EMB_FLOOR))), 1)


# ---------- LLM ----------

async def _groq(prompt: str) -> tuple[dict, str]:
    model = _env("GROQ_MODEL", "openai/gpt-oss-120b")
    async with httpx.AsyncClient(timeout=90) as c:
        r = await c.post("https://api.groq.com/openai/v1/chat/completions",
                         headers={"Authorization": f"Bearer {_env('GROQ_API_KEY')}"},
                         json={"model": model, "temperature": 0, "seed": 7, "reasoning_effort": "low",
                               "response_format": {"type": "json_object"},
                               "messages": [{"role": "system", "content": RUBRIC}, {"role": "user", "content": prompt}]})
    r.raise_for_status()
    return json.loads(r.json()["choices"][0]["message"]["content"]), f"groq:{model}"


async def _gemini(prompt: str) -> tuple[dict, str]:
    last = None
    for model in [m.strip() for m in _env("GEMINI_MODELS", "gemini-flash-lite-latest,gemini-flash-latest").split(",") if m.strip()]:
        async with httpx.AsyncClient(timeout=90) as c:
            r = await c.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                             headers={"x-goog-api-key": _env("GEMINI_API_KEY")},
                             json={"systemInstruction": {"parts": [{"text": RUBRIC}]},
                                   "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                                   "generationConfig": {"temperature": 0, "responseMimeType": "application/json"}})
        if r.status_code == 200:
            return json.loads(r.json()["candidates"][0]["content"]["parts"][0]["text"]), f"gemini:{model}"
        last = f"{model}: HTTP {r.status_code}"  # per-model daily quota: try the next one
    raise RuntimeError(last or "no Gemini model configured")


async def classify(batch: list[tuple[str, str]]) -> tuple[dict[str, dict], str]:
    prompt = "\n\n".join(f"id: {i}\n{ev}" for i, ev in batch)
    errors = []
    for call in ([_groq] if _env("GROQ_API_KEY") else []) + ([_gemini] if _env("GEMINI_API_KEY") else []):
        try:
            data, model = await call(prompt)
            return {str(p.get("id")): p for p in data.get("people", [])}, model
        except Exception as e:  # rate limit, timeout, malformed JSON: fall through to the next model
            errors.append(f"{call.__name__}: {e}")
    raise RuntimeError("; ".join(errors) or "no LLM key configured")


# ---------- fuse ----------

def engagement(c: Commenter) -> float:
    """Commenting on several of the five posts, or writing a substantive comment, is a mild signal."""
    substantive = any(len(e.text.split()) >= 12 and not e.by_post_author for e in c.comments)
    return min(100.0, 50 * (len(c.post_urls) - 1) + (50 if substantive else 0))


def fuse(parts: dict[str, float | None]) -> float:
    have = {k: v for k, v in parts.items() if v is not None}
    total = sum(WEIGHTS[k] for k in have) or 1
    return round(sum(WEIGHTS[k] * v for k, v in have.items()) / total, 1)


async def analyze(commenters: list[Commenter], posts: list[Post], batch_size: int = 15) -> tuple[list[RankedCommenter], dict]:
    posts_by_url = {p.url: p for p in posts}
    ev = {c.member_id: evidence(c, posts_by_url) for c in commenters}
    ids = list(ev)
    warnings, models = [], set()

    sims: dict[str, float] = {}
    try:
        by_id = {c.member_id: c for c in commenters}
        vecs = await embed(PERSONAS + NON_TARGETS + [own_text(by_id[i]) for i in ids])
        pos, neg, people = vecs[:len(PERSONAS)], vecs[len(PERSONAS):len(PERSONAS) + len(NON_TARGETS)], vecs[len(PERSONAS) + len(NON_TARGETS):]
        sims = {i: max(cosine(v, a) for a in pos) - max(cosine(v, a) for a in neg) for i, v in zip(ids, people)}
    except Exception as e:
        warnings.append(f"Embeddings unavailable, ranked without them: {e}")

    llm: dict[str, dict] = {}
    batches = [[(i, ev[i]) for i in ids[k:k + batch_size]] for k in range(0, len(ids), batch_size)]
    for res in await asyncio.gather(*(classify(b) for b in batches), return_exceptions=True):
        if isinstance(res, Exception):
            warnings.append(f"LLM batch failed, those people ranked on embeddings only: {res}")
        else:
            llm.update(res[0])
            models.add(res[1])

    ranked = []
    for c in commenters:
        j = llm.get(c.member_id) or {}
        parts = {
            "llm": float(j["score"]) if isinstance(j.get("score"), (int, float)) else None,
            "embedding": scale_similarity(sims[c.member_id]) if c.member_id in sims else None,
            "engagement": engagement(c),
        }
        analysis = Analysis(
            current_role=j.get("current_role"), organisation=j.get("organisation"), location=j.get("location"),
            indicators=[x for x in j.get("indicators") or [] if x in INDICATORS],
            llm_score=parts["llm"],
            explanation=(j.get("explanation") or "").replace("‑", "-") or "No LLM verdict; scored on embedding similarity and engagement only.",
        )
        ranked.append(RankedCommenter(**c.model_dump(), rank=0, relevance_score=fuse(parts),
                                      embedding_similarity=round(sims[c.member_id], 4) if c.member_id in sims else None,
                                      score_breakdown=parts, analysis=analysis))
    ranked.sort(key=lambda r: (-r.relevance_score, -len(r.comments), r.name))
    for n, r in enumerate(ranked, 1):
        r.rank = n
    method = {
        "llm_models": sorted(models), "embedding_model": _env("GEMINI_EMBED_MODEL", "gemini-embedding-001"),
        "weights": WEIGHTS, "embedding_margin_band": [EMB_FLOOR, EMB_CEIL], "personas": PERSONAS,
        "non_target_anchors": NON_TARGETS,
        "indicators": INDICATORS, "warnings": warnings,
    }
    return ranked, method
