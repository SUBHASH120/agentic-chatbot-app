import asyncio

from app.agent.graph import route_question


def test_document_question_routes_to_retrieval():
    state = asyncio.run(route_question({"question": "What does the PDF say?"}))
    assert state["route"] == "retrieve"


def test_general_question_routes_directly():
    state = asyncio.run(route_question({"question": "How do I make a pizza?"}))
    assert state["route"] == "answer"


def test_ceo_question_routes_to_retrieval():
    state = asyncio.run(route_question({"question": "Who is the CEO of the company?"}))
    assert state["route"] == "retrieve"


def test_current_affairs_question_routes_to_web_search():
    state = asyncio.run(route_question({"question": "Who is the current prime minister of India?"}))
    assert state["route"] == "web"
