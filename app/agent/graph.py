# LangGraph agent: routes questions between uploaded-document RAG, live Tavily
# web search, and direct general-knowledge answers.
from typing import Literal, TypedDict

import httpx
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_openai import ChatOpenAI
from langgraph.graph import END, START, StateGraph

from app.config import settings
from app.rag.service import retrieve


class AgentState(TypedDict, total=False):
    """Shared values passed and updated between LangGraph nodes."""
    question: str
    history: list[dict]
    context: list[str]
    images: list[dict]
    answer: str
    route: str


llm = None


def get_llm():
    """Return a reusable ChatOpenAI client; initialize it once per process."""
    global llm
    if llm is None:
        llm = ChatOpenAI(
            model=settings.openai_chat_model,
            api_key=settings.openai_api_key,
            temperature=0.2,
        )
    return llm


async def route_question(state: AgentState) -> dict:
    """Select WEB, DOCUMENT, or GENERAL routing for the user's question."""
    question = state["question"].lower()

    # Fast keyword routing avoids an extra model call for clearly live questions.
    web_terms = (
        "current", "latest", "today", "now", "recent", "breaking", "live",
        "this year", "this month", "prime minister", "president", "head of state",
        "news", "weather", "stock", "exchange rate", "election", "score",
        "image", "images", "photo", "photos", "picture", "pictures", "show me",
    )

    if any(term in question for term in web_terms):
        return {"route": "web"}

    # PDF and knowledge-base questions use document RAG instead of web search.
    document_terms = (
        "pdf", "document", "file", "uploaded", "upload", "according to",
        "in this", "in the", "ceo", "chief executive", "founder", "company",
        "revenue", "policy", "contract", "report", "resume", "cv", "employee",
        "what does", "where is", "summarize", "summary",
    )

    if any(term in question for term in document_terms):
        return {"route": "retrieve"}

    # The model performs the final classification for ambiguous questions.
    try:
        response = await get_llm().ainvoke([
            SystemMessage(content=(
                "Classify the question. Return exactly WEB when it needs live, current, or rapidly changing information. "
                "Return exactly DOCUMENT when it asks about uploaded files, documents, or facts likely stored in a knowledge base. "
                "Return exactly GENERAL for ordinary general-knowledge questions, recipes, greetings, or instructions."
            )),
            HumanMessage(content=state["question"]),
        ])
        classification = str(response.content).strip().upper()
    except Exception:
        return {"route": "answer", "answer": "The AI service is temporarily unavailable because the configured OpenAI key has no usable credits or quota. Please update billing, project limits, or the OpenAI API key."}

    if classification.startswith("WEB"):
        route = "web"
    elif classification.startswith("DOCUMENT"):
        route = "retrieve"
    else:
        route = "answer"
    return {"route": route}


async def search_web(state: AgentState) -> dict:
    """Search the live web through Tavily and return source-formatted context.

    Parameters:
        state: Agent state containing the user's question.

    Returns:
        dict: Search context or an explanatory configuration/error answer.
    """
    if not settings.tavily_api_key:
        return {
            "context": [],
            "answer": "Live web search is not configured. Set TAVILY_API_KEY in the .env file.",
        }

    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            response = await client.post(
                "https://api.tavily.com/search",
                json={
                    "api_key": settings.tavily_api_key,
                    "query": state["question"],
                    "search_depth": "advanced",
                    "max_results": 5,
                    "include_images": True,
                    "include_image_descriptions": True,
                },
            )
            response.raise_for_status()
            data = response.json()
    except httpx.HTTPError as exc:
        return {"context": [], "answer": f"Live web search failed: {exc}"}

    # Normalize each Tavily result into the same Source/Title/Content format
    # used by the answer node for citations and response source extraction.
    context = []
    for item in data.get("results", []):
        title = item.get("title", "Web result")
        url = item.get("url", "")
        content = item.get("content", "")
        if url:
            context.append(f"Source: {url}\nTitle: {title}\n{content}")

    images = []
    for item in data.get("images", []):
        if isinstance(item, dict):
            image_url = item.get("url")
            description = item.get("description", "")
        else:
            image_url = item
            description = ""
        if isinstance(image_url, str) and image_url.startswith(("http://", "https://")):
            images.append({"url": image_url, "description": description})
    return {"context": context, "images": images}


async def retrieve_context(state: AgentState) -> dict:
    """Retrieve semantically similar uploaded document chunks using pgvector."""
    documents = await retrieve(state["question"])
    return {"context": [f"Source: {doc.source}\n{doc.content}" for doc in documents]}


async def answer_question(state: AgentState) -> dict:
    """Generate the final answer using chat history and selected context."""
    if state.get("answer"):
        return {"answer": state["answer"]}

    history = [
        HumanMessage(content=item["content"])
        if item["role"] == "user"
        else AIMessage(content=item["content"])
        for item in state.get("history", [])
    ]
    context = "\n\n".join(state.get("context", []))

    if state.get("route") == "retrieve" and not context:
        return {
            "answer": "No uploaded document context is currently available. Please upload and ingest a PDF, TXT, or MD document, then ask the document-specific question again.",
            "route": "retrieve",
        }

    if state.get("route") == "web" and not context and not state.get("images"):
        answer = state.get("answer")
        if answer:
            return {"answer": answer}
        return {"answer": "No live web results were found. Please try rephrasing the question.", "route": "web"}

    system = (
        "You are a helpful agentic assistant. "
        "For document-specific questions, use only the retrieved document context and cite its filename. "
        "For live web-search questions, use the retrieved web results, identify the current answer, and cite source URLs. "
        "For image requests, describe the available images briefly and do not invent image URLs. "
        "For ordinary general knowledge, answer normally. Do not invent sources or facts."
    )

    messages = [SystemMessage(content=system), *history, HumanMessage(content=state["question"])]
    if context:
        messages.insert(-1, SystemMessage(content=f"Retrieved context:\n{context}"))
    images = state.get("images", [])
    if images:
        image_context = "\n".join(
            f"Image URL: {item['url']}\nDescription: {item.get('description', '')}"
            for item in images[:6]
        )
        messages.insert(-1, SystemMessage(content=f"Available image results:\n{image_context}"))

    chunks = []
    try:
        async for chunk in get_llm().astream(messages):
            if chunk.content:
                chunks.append(str(chunk.content))
    except Exception:
        return {
            "answer": "The AI service is temporarily unavailable because the configured OpenAI key has no usable credits or quota. Please update billing, project limits, or the OpenAI API key.",
            "route": state.get("route", "answer"),
        }
    return {"answer": "".join(chunks)}


def choose_route(state: AgentState) -> Literal["retrieve", "web", "answer"]:
    """Tell LangGraph which next node to execute based on the route value."""
    route = state["route"]
    return route if route in ("retrieve", "web") else "answer"


# Build the graph: START -> route -> (retrieve/web/answer) -> END.
builder = StateGraph(AgentState)
builder.add_node("route", route_question)
builder.add_node("retrieve", retrieve_context)
builder.add_node("web", search_web)
builder.add_node("answer", answer_question)
builder.add_edge(START, "route")
builder.add_conditional_edges(
    "route",
    choose_route,
    {"retrieve": "retrieve", "web": "web", "answer": "answer"},
)
builder.add_edge("retrieve", "answer")
builder.add_edge("web", "answer")
builder.add_edge("answer", END)
graph = builder.compile()


async def run_agent(question: str, history: list[dict] | None = None) -> dict:
    """Run one complete non-streaming agent request and return answer metadata."""
    result = await graph.ainvoke({"question": question, "history": history or [], "context": [], "images": []})
    image_items = result.get("images", [])
    return {
        "answer": result["answer"],
        "route": result["route"],
        "context": result.get("context", []),
        "images": [item["url"] for item in image_items if item.get("url")],
    }


async def run_agent_stream(question: str, history: list[dict] | None = None):
    """Yield LangChain response text chunks and final graph metadata."""
    route = "answer"
    context: list[str] = []
    images: list[dict] = []
    answer_parts: list[str] = []

    async for event in graph.astream_events(
        {"question": question, "history": history or [], "context": [], "images": []},
        version="v2",
    ):
        event_type = event["event"]

        if event_type == "on_chat_model_stream":
            content = event.get("data", {}).get("chunk", {}).content
            if content:
                text = str(content)
                answer_parts.append(text)
                yield {"type": "token", "text": text}

        elif event_type == "on_chain_end" and event.get("name") == "route":
            route = event.get("data", {}).get("output", {}).get("route", route)

        elif event_type == "on_chain_end" and event.get("name") in ("retrieve", "web"):
            output = event.get("data", {}).get("output", {})
            context = output.get("context", context)
            images = output.get("images", images)

    sources = sorted({
        item.split("\n", 1)[0].removeprefix("Source: ")
        for item in context
    })
    yield {
        "type": "done",
        "answer": "".join(answer_parts),
        "route": route,
        "sources": sources,
        "images": [item["url"] for item in images if item.get("url")],
        "context": context,
    }
