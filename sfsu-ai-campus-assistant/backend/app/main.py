import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from anthropic import APIError
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth import close_auth, current_user, init_auth
from app.auth import router as auth_router
from app.services.citations import (
    building_points,
    cited_sources,
    distance_lines,
    find_location,
    group_by_source,
    has_distance_intent,
    points_location,
    strip_citations,
)
from app.services.claude_service import check_config, generate_answer, standalone_question
from app.services.places import resolve_places
from app.services.rag_service import (
    RetrievalError,
    building_aliases,
    building_coordinates,
    close_rag,
    init_rag,
    retrieve_documents,
)

# The services read their settings from the environment at call time, so
# loading .env after the imports above is fine.
load_dotenv()

logger = logging.getLogger(__name__)

# Built React app (frontend/dist). Served from "/" so the UI and API share one
# origin in production; in development Vite serves the UI and proxies /api.
FRONTEND_DIST = Path(
    os.getenv(
        "FRONTEND_DIST",
        Path(__file__).resolve().parents[2] / "frontend" / "dist",
    )
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    check_config()
    init_rag()
    init_auth()
    yield
    close_auth()
    close_rag()


app = FastAPI(title="SFSU AI Campus Assistant API", version="0.1.0", lifespan=lifespan)

# Allow the local React frontend to call FastAPI
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)

# Registered before the static-file mount below so /api/auth/* is matched first.
app.include_router(auth_router)


# Define the expected request body
class HistoryTurn(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=4000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    history: list[HistoryTurn] = Field(default_factory=list, max_length=12)
    # Browser's IANA time zone; unknown or missing falls back to campus time.
    timezone: str | None = Field(default=None, max_length=64)


# Liveness: the process is up. Used by run.sh and systemd-style checks.
@app.get("/api/health")
async def health_check():
    return {"status": "ok"}


# Chat endpoint. Requires a signed-in user: the frontend route guard only hides
# the page, so the API has to enforce access itself.
@app.post("/api/chat")
async def chat(request: ChatRequest, user: str = Depends(current_user)):
    question = request.message.strip()

    if not question:
        raise HTTPException(status_code=422, detail="Message cannot be empty")

    history = [turn.model_dump() for turn in request.history]
    search_question = question
    points: list[dict] = []

    try:
        search_question = await standalone_question(question, history)

        # Step 1: Retrieve chunks and merge them into one numbered document per source
        documents = group_by_source(await retrieve_documents(search_question))

        # Step 2: Generate answer using Claude
        points = building_points(
            search_question, documents, building_coordinates(), building_aliases()
        )
        if len(points) < 2 and has_distance_intent(search_question):
            points = await resolve_places(
                search_question, building_coordinates(), building_aliases()
            ) or points
        distances = distance_lines(points)
        extra = {"distances": distances} if distances else {}
        answer = await generate_answer(question, documents, request.timezone, history, **extra)

    except (RetrievalError, APIError):
        logger.exception("Upstream AI service failure")
        raise HTTPException(
            status_code=502, detail="An AI service is temporarily unavailable"
        )

    # Step 3: Send the answer with only the sources it cites. The [n] markers
    # pick the sources and map pin, then come out of the text students read.
    response = {"answer": strip_citations(answer), "sources": cited_sources(answer, documents)}
    location = points_location(points) or find_location(
        search_question, answer, documents, building_coordinates()
    )
    if location:
        response["location"] = location
    return response


class SPAStaticFiles(StaticFiles):
    """Static files plus a fallback for client-side routes.

    The React app owns URLs like /chat, but there is no chat file on disk, so a
    plain StaticFiles mount would answer a refresh on /chat with a 404. Any
    missing non-API path gets index.html instead, and React Router takes over.
    """

    async def get_response(self, path, scope):
        try:
            return await super().get_response(path, scope)
        except StarletteHTTPException as exc:
            # A mistyped /api/... URL should stay a real 404, not an HTML page.
            if exc.status_code == 404 and not path.startswith("api/"):
                return await super().get_response("index.html", scope)
            raise


# Mounted last so /api/* routes above take precedence.
if FRONTEND_DIST.is_dir():
    app.mount("/", SPAStaticFiles(directory=FRONTEND_DIST, html=True), name="frontend")
