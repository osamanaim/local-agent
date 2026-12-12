from langchain_core.language_models import BaseChatModel
from langchain_core.messages import SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import START, MessagesState, StateGraph
from langgraph.graph.state import CompiledStateGraph
from langgraph.prebuilt import ToolNode, tools_condition

from local_agent.agents.chat.prompts import SYSTEM_PROMPT
from local_agent.agents.chat.tools import TOOLS


def build_graph(
    model: BaseChatModel, 
    checkpointer: BaseCheckpointSaver | None = None
) -> CompiledStateGraph:
    model_with_tools = model.bind_tools(TOOLS)

    def respond(state: MessagesState):
        # The system prompt is added per call, so it is never stored in history.
        messages = [SystemMessage(SYSTEM_PROMPT), *state["messages"]]
        return {"messages": [model_with_tools.invoke(messages)]}

    builder = StateGraph(MessagesState)
    builder.add_node("respond", respond)
    # A tool that raises is reported to the model instead of ending the turn.
    builder.add_node("tools", ToolNode(TOOLS, handle_tool_errors=True))
    builder.add_edge(START, "respond")
    # Goes to "tools" if the model asked for one, otherwise ends the turn.
    builder.add_conditional_edges("respond", tools_condition)
    builder.add_edge("tools", "respond")
    return builder.compile(checkpointer=checkpointer)
