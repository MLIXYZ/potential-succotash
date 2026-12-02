import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from anthropic import APIError
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.auth import auth_ready, close_auth, current_user, init_auth
from app.auth import router as auth_router
from app.ratelimit import chat_limiter
from app.services.citations import cited_sources, find_location, group_by_source
from app.services.claude_service import check_config, generate_answer
from app.services.rag_service import (
    RetrievalError,
    close_rag,
    init_rag,
    rag_ready,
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
class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    # Browser's IANA time zone; unknown or missing falls back to campus time.
    timezone: str | None = Field(default=None, max_length=64)


# Liveness: the process is up. Used by run.sh and systemd-style checks.
@app.get("/api/health")
async def health_check():
    return {"status": "ok"}


# Readiness: the process can actually answer (database, model, config).
@app.get("/api/ready")
async def readiness_check():
    checks = {"auth": auth_ready(), "retrieval": rag_ready()}
    try:
        check_config()
        checks["generation"] = True
    except RuntimeError:
        checks["generation"] = False
    ready = all(checks.values())
    return JSONResponse(
        status_code=200 if ready else 503,
        content={"status": "ready" if ready else "not ready", "checks": checks},
    )


# Chat endpoint. Requires a signed-in user: the frontend route guard only hides
# the page, so the API has to enforce access itself.
@app.post("/api/chat")
async def chat(request: ChatRequest, user: str = Depends(current_user)):
    question = request.message.strip()

    if not question:
        raise HTTPException(status_code=422, detail="Message cannot be empty")

    chat_limiter.hit(f"user:{user}")

    try:
        # Step 1: Retrieve chunks and merge them into one numbered document per source
        documents = group_by_source(await retrieve_documents(question))

        # Step 2: Generate answer using Claude
        answer = await generate_answer(question, documents, request.timezone)

    except (RetrievalError, APIError):
        logger.exception("Upstream AI service failure")
        raise HTTPException(
            status_code=502, detail="An AI service is temporarily unavailable"
        )

    # Step 3: Send the answer with only the sources it cites
    response = {"answer": answer, "sources": cited_sources(answer, documents)}
    location = find_location(question, answer, documents)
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
