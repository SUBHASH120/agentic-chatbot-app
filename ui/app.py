# Streamlit browser interface for the FastAPI backend.
import os
import re
import uuid
import hashlib

import httpx
import streamlit as st

# This URL is environment-configurable so Docker and local development can differ.
API_URL = os.getenv("STREAMLIT_API_URL", "http://localhost:8000")

# Configure browser title, favicon, and full-width layout.
st.set_page_config(page_title="Agentic RAG Chatbot", page_icon="🤖", layout="wide")
st.title("🤖 Agentic RAG Chatbot")
st.caption("LangGraph routing · PostgreSQL pgvector · OpenAI")


def extract_image_urls(text: str) -> list[str]:
    """Extract Markdown image targets and direct HTTP(S) image URLs from text."""
    urls = re.findall(r"!\[[^\]]*\]\((https?://[^)\s]+)\)", text)
    urls.extend(re.findall(r"(?<![=!\[])https?://[^\s)>]+", text))

    result = []
    seen = set()
    for url in urls:
        clean = url.rstrip(".,;)" )
        if clean not in seen and re.search(r"\.(?:png|jpe?g|webp|gif)(?:[?#].*)?$", clean, re.I):
            seen.add(clean)
            result.append(clean)
    return result


def render_answer_images(answer: str, image_urls: list[str] | None = None) -> None:
    """Render unique image results and provide a download button for each."""
    candidates = list(image_urls or []) + extract_image_urls(answer)
    rendered = set()

    for index, url in enumerate(candidates, start=1):
        if url in rendered:
            continue
        if not url.startswith(("http://", "https://")):
            continue

        try:
            st.image(
                url,
                width="stretch",
                alt=f"Generated image result {index}",
            )
            rendered.add(url)

            response = httpx.get(url, timeout=30)
            response.raise_for_status()

            content_type = response.headers.get("content-type", "image/jpeg").split(";", 1)[0]
            extension = {
                "image/png": ".png",
                "image/jpeg": ".jpg",
                "image/webp": ".webp",
                "image/gif": ".gif",
            }.get(content_type, ".jpg")
            url_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()[:10]
            answer_hash = hashlib.sha256(answer.encode("utf-8")).hexdigest()[:8]

            st.download_button(
                "Download image",
                data=response.content,
                file_name=f"chatbot-image-{url_hash}{extension}",
                mime=content_type,
                key=f"download-{answer_hash}-{url_hash}-{index}",
                width="stretch",
            )
        except Exception:
            st.caption(f"Image unavailable: {url}")

def get_session_id() -> str:
    """Create or return the current chat session ID.

    Parameters:
        None

    Returns:
        str: The session ID stored in the browser URL query parameters.
    """
    if "session_id" not in st.query_params:
        st.query_params["session_id"] = str(uuid.uuid4())
    return str(st.query_params["session_id"])


# Store the URL/session ID where every chat API call can find it.
st.session_state.session_id = get_session_id()
if "messages" not in st.session_state:
    try:
        # Restore messages saved in PostgreSQL for this session ID.
        response = httpx.get(
            f"{API_URL}/api/conversations/{get_session_id()}",
            timeout=30,
        )
        response.raise_for_status()
        st.session_state.messages = response.json()["messages"]
    except Exception:
        st.session_state.messages = []

with st.sidebar:
    st.subheader("Chat history")

    if st.button("New conversation", use_container_width=True):
        # Generate a different URL ID and clear only this browser session's messages.
        new_session_id = str(uuid.uuid4())
        st.query_params["session_id"] = new_session_id
        st.session_state.session_id = new_session_id
        st.session_state.messages = []
        st.rerun()

    try:
        # Populate conversation titles in the sidebar.
        history_response = httpx.get(f"{API_URL}/api/conversations", timeout=30)
        history_response.raise_for_status()
        conversations = history_response.json()["conversations"]
        for conversation in conversations:
            is_current = conversation["session_id"] == st.session_state.session_id
            label = ("▶ " if is_current else "") + conversation["title"]
            if st.button(
                label,
                key=f"history-{conversation['session_id']}",
                use_container_width=True,
            ):
                # Switching a conversation changes the URL and loads its saved messages.
                selected_id = conversation["session_id"]
                st.query_params["session_id"] = selected_id
                st.session_state.session_id = selected_id

                messages_response = httpx.get(
                    f"{API_URL}/api/conversations/{selected_id}",
                    timeout=30,
                )
                messages_response.raise_for_status()
                st.session_state.messages = messages_response.json()["messages"]
                st.rerun()
    except Exception:
        st.caption("Chat history unavailable")

    st.divider()
    st.subheader("Knowledge base")

    # Uploaded files are sent to the FastAPI ingestion endpoint for RAG indexing.
    uploaded = st.file_uploader("Upload PDF, TXT, or MD", type=["pdf", "txt", "md"])
    if uploaded and st.button("Ingest document"):
        with st.spinner("Indexing document..."):
            response = httpx.post(
                f"{API_URL}/api/documents",
                files={"file": (uploaded.name, uploaded.getvalue())},
                timeout=120,
            )
        if response.status_code == 200:
            st.success(f"Indexed {response.json()['chunks']} chunks")
        else:
            st.error(response.text)

# Render previously loaded and newly received chat messages.
for message in st.session_state.messages:
    with st.chat_message(message["role"]):
        st.markdown(message["content"])
        if message["role"] == "assistant":
            render_answer_images(message["content"])

prompt = st.chat_input("Ask a question")
if prompt:
    st.session_state.messages.append({"role": "user", "content": prompt})
    with st.chat_message("user"):
        st.markdown(prompt)

    with st.chat_message("assistant"):
        thinking_placeholder = st.empty()
        answer_placeholder = st.empty()
        answer = ""
        sources = []
        images = []

        thinking_placeholder.markdown(
            """
            <div style="display:flex;align-items:center;gap:10px;color:#64748b;margin:8px 0;">
                <div style="width:16px;height:16px;border:2px solid #cbd5e1;border-top-color:#64748b;border-radius:50%;animation:spin 0.8s linear infinite;"></div>
                <span>Thinking...</span>
            </div>
            <style>@keyframes spin {to {transform: rotate(360deg);}}</style>
            """,
            unsafe_allow_html=True,
        )

        try:
            # Send the prompt and session ID to the FastAPI chat endpoint.
            response = httpx.post(
                f"{API_URL}/api/chat",
                json={"session_id": st.session_state.session_id, "message": prompt},
                timeout=120,
            )
            response.raise_for_status()
            data = response.json()
            answer = data["answer"]
            sources = data["sources"]
            images = data.get("images", [])

            thinking_placeholder.empty()
            answer_placeholder.markdown(answer)
            render_answer_images(answer, images)
        except Exception as exc:
            answer = f"Could not reach the agent API: {exc}"
            thinking_placeholder.empty()
            answer_placeholder.error(answer)

    st.session_state.messages.append({"role": "assistant", "content": answer})
