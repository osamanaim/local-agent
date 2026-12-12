import pytest
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, ToolCall
from langchain_core.outputs import ChatGenerationChunk
from langgraph.checkpoint.memory import InMemorySaver

from local_agent.agents.chat import build_graph
from local_agent.service import stream_reply

TOOL_CALL = AIMessage("", tool_calls=[ToolCall(name="current_time", args={}, id="1")])


class FakeModel(GenericFakeChatModel):
    """Adds what the stock fake lacks: binding tools and streaming a tool call."""

    def bind_tools(self, tools, **kwargs):
        return self

    def _stream(self, *args, **kwargs):
        reply = next(self.messages)
        if reply.tool_calls:
            chunk = AIMessageChunk("", tool_calls=reply.tool_calls)
            yield ChatGenerationChunk(message=chunk)
        else:
            text_only = GenericFakeChatModel(messages=iter([reply]))
            yield from text_only._stream(*args, **kwargs)


class Replies:
    """Hands out replies in order, raising any that are exceptions."""

    def __init__(self, *replies):
        self.replies = iter(replies)

    def __iter__(self):
        return self

    def __next__(self):
        reply = next(self.replies)
        if isinstance(reply, Exception):
            raise reply
        return reply


def fake_graph(*replies):
    model = FakeModel(messages=Replies(*replies))
    return build_graph(model, checkpointer=InMemorySaver())


def messages(graph, thread_id):
    state = graph.get_state({"configurable": {"thread_id": thread_id}})
    return state.values["messages"]


def history(graph, thread_id):
    return [message.text for message in messages(graph, thread_id)]


def test_streams_replies_and_keeps_history():
    graph = fake_graph(AIMessage("hello there"), AIMessage("still here"))

    first = list(stream_reply(graph, "hi", "t1"))
    second = list(stream_reply(graph, "you there?", "t1"))

    assert len(first) > 1  # arrived in pieces, not all at once
    assert "".join(first) == "hello there"
    assert "".join(second) == "still here"
    assert history(graph, "t1") == ["hi", "hello there", "you there?", "still here"]


def test_runs_tool_and_streams_only_the_answer():
    graph = fake_graph(TOOL_CALL, AIMessage("it is noon"))

    reply = "".join(stream_reply(graph, "what time is it?", "t1"))

    assert reply == "it is noon"
    types = [message.type for message in messages(graph, "t1")]
    assert types == ["human", "ai", "tool", "ai"]
    assert messages(graph, "t1")[2].status == "success"


@pytest.mark.parametrize("before_failure", [[], [TOOL_CALL]])
def test_failed_turn_is_not_kept_in_history(before_failure):
    graph = fake_graph(
        AIMessage("ok"),
        *before_failure,
        RuntimeError("model down"),
        AIMessage("back again"),
    )
    list(stream_reply(graph, "first", "t1"))

    with pytest.raises(RuntimeError):
        list(stream_reply(graph, "lost", "t1"))
    assert history(graph, "t1") == ["first", "ok"]

    assert "".join(stream_reply(graph, "retry", "t1")) == "back again"
    assert history(graph, "t1") == ["first", "ok", "retry", "back again"]
