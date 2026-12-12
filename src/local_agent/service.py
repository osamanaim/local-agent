"""What every frontend calls to talk to an agent."""

from collections.abc import Iterator
from uuid import uuid4

from langchain_core.messages import HumanMessage, RemoveMessage
from langgraph.graph.state import CompiledStateGraph


def stream_reply(graph: CompiledStateGraph, text: str, thread_id: str) -> Iterator[str]:
    """Send a user message and yield the reply as text chunks.

    The graph needs a checkpointer; thread_id selects the conversation.
    """
    config = {"configurable": {"thread_id": thread_id}}
    message = HumanMessage(text, id=str(uuid4()))
    try:
        for chunk, _metadata in graph.stream(
            {"messages": [message]}, config, stream_mode="messages"
        ):
            if chunk.text:
                yield chunk.text
    except Exception:
        # Drop the unanswered message so it isn't resent with the next one.
        graph.update_state(config, {"messages": [RemoveMessage(id=message.id)]})
        raise
