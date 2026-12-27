"""What every frontend calls to talk to an agent."""

from collections.abc import Callable, Iterator

from langchain_core.messages import AIMessage, HumanMessage, RemoveMessage
from langgraph.graph import START
from langgraph.graph.message import REMOVE_ALL_MESSAGES
from langgraph.graph.state import CompiledStateGraph
from langgraph.types import Command

# Steps per turn. Each tool round takes two: the model call and the tool run.
MAX_STEPS = 25


def deny(request: dict) -> bool:
    return False


def stream_reply(
    graph: CompiledStateGraph,
    text: str,
    thread_id: str,
    approve: Callable[[dict], bool] = deny,
) -> Iterator[str]:
    """Send a user message and yield the reply as text chunks.

    The graph needs a checkpointer; thread_id selects the conversation.
    approve answers a tool's request for approval. It defaults to no, so a
    frontend that doesn't handle approvals can't post by accident.
    """
    config = {"configurable": {"thread_id": thread_id}, "recursion_limit": MAX_STEPS}
    history = graph.get_state(config).values.get("messages", [])
    try:
        step = {"messages": [HumanMessage(text)]}
        while step:
            for chunk, _metadata in graph.stream(step, config, stream_mode="messages"):
                # Tool results are streamed too, but only the model's text is the reply.
                if isinstance(chunk, AIMessage) and chunk.text:
                    yield chunk.text
            # Tools waiting for approval pause the graph; answer them and carry on.
            waiting = graph.get_state(config).interrupts
            step = Command(resume={w.id: approve(w.value) for w in waiting}) if waiting else None
    except Exception:
        # Undo the whole turn so a half-finished one isn't resent with the next message.
        restored = [RemoveMessage(id=REMOVE_ALL_MESSAGES), *history]
        graph.update_state(config, {"messages": restored}, as_node=START)
        raise
