import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage
from langgraph.checkpoint.memory import InMemorySaver

from local_agent.agents.chat import build_graph
from local_agent.service import stream_reply


def fake_graph(*replies):
    model = GenericFakeChatModel(messages=iter(replies))
    return build_graph(model, checkpointer=InMemorySaver())


def history(graph, thread_id):
    state = graph.get_state({"configurable": {"thread_id": thread_id}})
    return [message.text for message in state.values["messages"]]


def test_streams_replies_and_keeps_history():
    graph = fake_graph(AIMessage("hello there"), AIMessage("still here"))

    first = list(stream_reply(graph, "hi", "t1"))
    second = list(stream_reply(graph, "you there?", "t1"))

    assert len(first) > 1  # arrived in pieces, not all at once
    assert "".join(first) == "hello there"
    assert "".join(second) == "still here"
    assert history(graph, "t1") == ["hi", "hello there", "you there?", "still here"]


def test_failed_turn_is_not_kept_in_history():
    def replies():
        yield AIMessage("ok")
        raise RuntimeError("model down")

    model = GenericFakeChatModel(messages=replies())
    graph = build_graph(model, checkpointer=InMemorySaver())
    list(stream_reply(graph, "first", "t1"))

    with pytest.raises(RuntimeError):
        list(stream_reply(graph, "lost", "t1"))

    assert history(graph, "t1") == ["first", "ok"]
