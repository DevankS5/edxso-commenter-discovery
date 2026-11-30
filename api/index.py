"""HTTP API. One endpoint per stage so the UI can show each stage finishing; the server keeps no state."""

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402
from fastapi import FastAPI, HTTPException  # noqa: E402
from fastapi.responses import FileResponse, PlainTextResponse  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

from discovery.analyze import analyze  # noqa: E402
from discovery.models import Commenter, Post, RunResult  # noqa: E402
from discovery.pipeline import discover_posts, find_commenters, to_csv  # noqa: E402
from discovery.providers import RECORDED_DIR, ProviderError  # noqa: E402

app = FastAPI(title="EDXSO LinkedIn Commenter Discovery")
Phrase = Field(min_length=2, max_length=100)
Mode = Field("recorded", pattern="^(recorded|live|supplied)$")


class PostsReq(BaseModel):
    phrase: str = Phrase
    mode: str = Mode
    urls: list[str] | None = Field(None, max_length=5)


class CommentersReq(BaseModel):
    phrase: str = Phrase
    mode: str = Mode
    posts: list[Post] = Field(max_length=5)


class AnalyzeReq(BaseModel):
    commenters: list[Commenter] = Field(max_length=300)
    posts: list[Post] = Field(max_length=5)


async def guarded(coro):
    try:
        return await coro
    except ProviderError as e:
        raise HTTPException(400, str(e))
    except httpx.HTTPStatusError as e:  # say which upstream failed and how, never echo its body or URL
        raise HTTPException(502, f"Upstream {e.request.url.host} returned HTTP {e.response.status_code}")
    except Exception as e:
        raise HTTPException(502, f"Upstream service unavailable ({type(e).__name__})")


@app.get("/api/config")
def config():
    return {
        "live_available": bool(os.getenv("FIRECRAWL_API_KEY")),
        "llm_available": bool(os.getenv("GROQ_API_KEY") or os.getenv("GEMINI_API_KEY")),
        "embeddings_available": bool(os.getenv("GEMINI_API_KEY")),
        "recorded_phrases": [p.stem for p in RECORDED_DIR.glob("*.json")],
    }


@app.post("/api/posts")
async def posts(req: PostsReq):
    found, provider = await guarded(discover_posts(req.phrase, req.mode, req.urls))
    return {"posts": found, "provider": provider}


@app.post("/api/commenters")
async def commenters(req: CommentersReq):
    people, stats = await guarded(find_commenters(req.phrase, req.mode, req.posts))
    return {"commenters": people, "stats": stats}


@app.post("/api/analyze")
async def analyze_route(req: AnalyzeReq):
    ranked, method = await guarded(analyze(req.commenters, req.posts))
    return {"commenters": ranked, "method": method}


@app.post("/api/export.csv", response_class=PlainTextResponse)
def export_csv(result: RunResult):
    return PlainTextResponse(to_csv(result), media_type="text/csv; charset=utf-8")


@app.get("/")
def home():  # local dev; on Vercel public/ is served by the CDN
    return FileResponse(ROOT / "public" / "index.html")
