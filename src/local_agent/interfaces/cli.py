from uuid import uuid4

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.errors import GraphRecursionError

from local_agent import config
from local_agent.agents.chat import build_graph
from local_agent.llm import ModelError, get_model
from local_agent.service import stream_reply


def approve_post(request: dict) -> bool:
    """Show a post and ask before sending it. Ctrl-C and Ctrl-D quit without posting."""
    print(f"\n\n--- Post to {request['channel']} ---\n{request['text']}\n---")
    approved = input("Post this? [y/N] ").strip().lower() == "y"
    print("agent> ", end="", flush=True)
    return approved


def run() -> None:
    graph = build_graph(get_model(), checkpointer=InMemorySaver())
    thread_id = str(uuid4())
    print("Type a message. Ctrl-D or 'exit' to quit.")

    try:
        while True:
            text = input("\nyou> ").strip()
            if text == "exit":
                break
            if not text:
                continue
            try:
                print("agent> ", end="", flush=True)
                for chunk in stream_reply(graph, text, thread_id, approve=approve_post):
                    print(chunk, end="", flush=True)
                print()
            except ModelError as error:
                print(f"\nCouldn't get a reply from {config.LLM_BASE_URL}: {error}")
                print("Is the model server running? Start it with scripts/serve.sh")
            except GraphRecursionError:
                print("\nGave up after too many tool calls. Try rephrasing.")
    except (EOFError, KeyboardInterrupt):
        print()
