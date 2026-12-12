# FastAPI application entry point. This file exposes HTTP endpoints for chat,
# document ingestion, conversation history, and backend health checks.
from contextlib import asynccontextmanager
import json

from fastapi import Depends, FastAPI, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.graph import run_agent, run_agent_stream
from app.api.schemas import ChatRequest, ChatResponse, IngestResponse
from app.db.database import get_db, init_db
from app.db.models import Conversation
from app.rag.service import ingest_document


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize database tables and the pgvector extension on startup."""
    await init_db()
    yield


app = FastAPI(title="Agentic RAG Chatbot", version="0.1.0", lifespan=lifespan)


@app.get("/api/health")
async def health():
    """Return a simple response to confirm that the API process is running."""
    return {"status": "ok"}


@app.post("/api/chat", response_model=ChatResponse)
async def chat(payload: ChatRequest, db: AsyncSession = Depends(get_db)):
    """Process a chat message, retain history, and return the agent result.

    Parameters:
        payload: Session ID and user message from the API request.
        db: Async SQLAlchemy database session supplied by FastAPI.

    Returns:
        ChatResponse: Answer, selected route, session ID, and source names.
    """
    # Load the latest conversation entries so the agent can maintain context.
    result_history = await db.execute(
        select(Conversation)
        .where(Conversation.session_id == payload.session_id)
        .order_by(Conversation.created_at.desc())
        .limit(12)
    )
    rows = list(reversed(result_history.scalars().all()))
    history = [{"role": row.role, "content": row.content} for row in rows]

    result = await run_agent(payload.message, history)

    # Save both the user question and assistant answer in PostgreSQL.
    db.add_all([
        Conversation(session_id=payload.session_id, role="user", content=payload.message),
        Conversation(session_id=payload.session_id, role="assistant", content=result["answer"]),
    ])
    await db.commit()

    sources = sorted({item.split("\n", 1)[0].removeprefix("Source: ") for item in result["context"]})
    return ChatResponse(
        session_id=payload.session_id,
        answer=result["answer"],
        route=result["route"],
        sources=sources,
        images=result.get("images", []),
    )


@app.post("/api/documents", response_model=IngestResponse)
async def upload_document(file: UploadFile):
    """Validate and ingest an uploaded PDF, TXT, or Markdown document."""
    if not file.filename:
        raise HTTPException(status_code=400, detail="Filename is required")

    allowed_extensions = (".pdf", ".txt", ".md")
    if not file.filename.lower().endswith(allowed_extensions):
        raise HTTPException(status_code=400, detail="Only PDF, TXT, and MD files are supported")

    data = await file.read()
    try:
        chunks = await ingest_document(file.filename, data)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"Document ingestion failed: {exc}") from exc
    return IngestResponse(filename=file.filename, chunks=chunks)


@app.get("/api/conversations/{session_id}")
async def get_conversation(session_id: str, db: AsyncSession = Depends(get_db)):
    """Return all messages belonging to one browser chat session."""
    result = await db.execute(
        select(Conversation)
        .where(Conversation.session_id == session_id)
        .order_by(Conversation.created_at.asc())
    )
    rows = result.scalars().all()
    return {
        "session_id": session_id,
        "messages": [{"role": row.role, "content": row.content} for row in rows],
    }


@app.get("/api/conversations")
async def list_conversations(db: AsyncSession = Depends(get_db)):
    """Build the sidebar chat-history list from stored conversations."""
    latest = await db.execute(
        select(
            Conversation.session_id,
            func.max(Conversation.created_at).label("updated_at"),
            func.count(Conversation.id).label("message_count"),
        )
        .group_by(Conversation.session_id)
        .order_by(func.max(Conversation.created_at).desc())
    )

    conversations = []
    for row in latest.all():
        first = await db.execute(
            select(Conversation.content)
            .where(Conversation.session_id == row.session_id)
            .order_by(Conversation.created_at.asc(), Conversation.id.asc())
            .limit(1)
        )
        first_message = first.scalar_one_or_none() or "New conversation"
        title = first_message.strip().replace("\n", " ")
        if len(title) > 36:
            title = title[:33] + "..."
        conversations.append({
            "session_id": row.session_id,
            "title": title,
            "message_count": row.message_count,
            "updated_at": row.updated_at.isoformat(),
        })

    return {"conversations": conversations}


@app.post("/api/chat/stream")
async def chat_stream(payload: ChatRequest, db: AsyncSession = Depends(get_db)):
    """Stream agent tokens and final metadata using Server-Sent Events."""
    result_history = await db.execute(
        select(Conversation)
        .where(Conversation.session_id == payload.session_id)
        .order_by(Conversation.created_at.desc())
        .limit(12)
    )
    rows = list(reversed(result_history.scalars().all()))
    history = [{"role": row.role, "content": row.content} for row in rows]

    async def event_stream():
        async for chunk in run_agent_stream(payload.message, history):
            if chunk["type"] == "done":
                # Persist the final streamed response as a complete message.
                db.add_all([
                    Conversation(session_id=payload.session_id, role="user", content=payload.message),
                    Conversation(session_id=payload.session_id, role="assistant", content=chunk["answer"]),
                ])
                await db.commit()
            yield f"data: {json.dumps(chunk)}\n\n"

    return StreamingResponse(event_stream(), media_type="text/event-stream")
