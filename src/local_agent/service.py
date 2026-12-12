"""What every frontend calls to talk to an agent."""

from collections.abc import Iterator

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage
from langgraph.graph import START
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.graph.state import CompiledStateGraph

# Steps per turn. Each tool round takes two: the model call and the tool run.
MAX_STEPS = 25


def stream_reply(graph: CompiledStateGraph, text: str, thread_id: str) -> Iterator[str]:
    """Send a user message and yield the reply as text chunks.

    The graph needs a checkpointer; thread_id selects the conversation.
    """
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": MAX_STEPS}
    history = graph.get_state(config).values.get("messages", [])
    try:
        for chunk, _metadata in graph.stream(
            {"messages": [HumanMessage(text)]}, config, stream_mode="messages"
        ):
            # Tool results are streamed too, but only the model's text is the reply.
            if isinstance(chunk, AIMessage) and chunk.text:
                yield chunk.text
    except Exception:
        # Undo the whole turn so a half-finished one isn't resent with the next message.
        restored = [RemoveMessage(id=REMOVE_ALL_MESSAGES), *history]
        graph.update_state(config, {"messages": restored}, as_node=START)
        raise
