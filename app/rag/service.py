# RAG service: converts uploaded files into text chunks, creates OpenAI embeddings,
# stores vectors in PostgreSQL, and retrieves semantically similar chunks.
from pathlib import Path

from langchain_core.documents import Document as LangDocument
from langchain_openai import OpenAIEmbeddings
from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader
from sqlalchemy import delete, select

from app.config import settings
from app.db.database import SessionLocal
from app.db.models import Document


embeddings = None


def get_embeddings():
    """Return a reusable OpenAI embeddings client, creating it only once."""
    global embeddings
    if embeddings is None:
        embeddings = OpenAIEmbeddings(
            model=settings.openai_embedding_model,
            api_key=settings.openai_api_key,
        )
    return embeddings


# Overlapping chunks preserve context across section boundaries in uploaded files.
splitter = RecursiveCharacterTextSplitter(chunk_size=1000, chunk_overlap=150)


def extract_text(filename: str, data: bytes) -> str:
    """Extract UTF-8 text from TXT/Markdown or text pages from a PDF.

    Parameters:
        filename: Original uploaded filename and file-type indicator.
        data: Raw uploaded file bytes.

    Returns:
        str: Extracted document text.
    """
    if filename.lower().endswith(".pdf"):
        from io import BytesIO
        reader = PdfReader(BytesIO(data))
        return "\n".join(page.extract_text() or "" for page in reader.pages)
    return data.decode("utf-8", errors="ignore")


async def ingest_document(filename: str, data: bytes) -> int:
    """Chunk an uploaded document, generate embeddings, and replace stored chunks."""
    text = extract_text(filename, data).strip()
    if not text:
        raise ValueError("The document contains no extractable text")

    chunks = splitter.split_documents([LangDocument(page_content=text, metadata={"source": filename})])
    vectors = await get_embeddings().aembed_documents([chunk.page_content for chunk in chunks])

    async with SessionLocal() as session:
        # Re-uploading the same filename replaces its old vectors instead of duplicating them.
        await session.execute(delete(Document).where(Document.source == filename))
        session.add_all([
            Document(source=filename, content=chunk.page_content, embedding=vector)
            for chunk, vector in zip(chunks, vectors)
        ])
        await session.commit()
    return len(chunks)


async def retrieve(query: str, limit: int = 4) -> list[Document]:
    """Embed a question and return the closest document chunks using cosine distance."""
    query_vector = await get_embeddings().aembed_query(query)
    async with SessionLocal() as session:
        result = await session.execute(
            select(Document)
            .order_by(Document.embedding.cosine_distance(query_vector))
            .limit(limit)
        )
        return list(result.scalars().all())
