import json
from typing import Any, TypedDict

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from local_agent.agents.resume.checks import Choice, choose
from local_agent.agents.resume.facts import Bullet, Resume
from local_agent.agents.resume.layout import Page, one_page
from local_agent.agents.resume.prompts import POSTING, RANK, REWORD, SYSTEM_PROMPT
from local_agent.jobs import Job

# A long posting keeps its start and end, since requirements often come last.
HEAD_CHARS = 8000
TAIL_CHARS = 4000
# How many of the top bullets to reword. The rest keep the user's wording, which saves time and matters less.
REWORD_TOP = 8


class ResumeState(TypedDict, total=False):
    # Given
    job: Job
    resume: Resume
    # Made along the way
    ranked: list[Choice]  # every bullet, most relevant first
    page: Page


def shorten(description: str) -> str:
    if len(description) <= HEAD_CHARS + TAIL_CHARS:
        return description
    return f"{description[:HEAD_CHARS]}\n[...]\n{description[-TAIL_CHARS:]}"


def describe(bullets: list[Bullet]) -> str:
    return "\n".join(f"[{b.id}] {b.text}" + (f" [{', '.join(b.tech)}]" if b.tech else "") for b in bullets)


def record(**properties: dict) -> dict:
    """JSON schema for an object with exactly these keys."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


def order_schema(bullets: list[Bullet]) -> dict:
    id = {"type": "string", "enum": [bullet.id for bullet in bullets]}
    return record(ids={"type": "array", "items": id, "maxItems": len(bullets)})


def rewrites_schema(bullets: list[Bullet]) -> dict:
    text = {"type": "string"}
    # Picking the terms before writing makes the model use them. Without it, it copies the bullet.
    rewrite = record(terms={"type": "array", "items": text, "maxItems": 4}, text=text)
    # A key per bullet, so the model can't skip one or make one up.
    return record(**{bullet.id: rewrite for bullet in bullets})


def ask(model: BaseChatModel, job: Job, task: str, schema: dict) -> dict[str, Any]:
    """Send one request about a posting. The server holds the reply to the schema."""
    posting = POSTING.format(title=job.title, company=job.company, description=shorten(job.description))
    reply_format = {"type": "json_schema", "json_schema": {"name": "reply", "strict": True, "schema": schema}}
    writer = model.bind(temperature=0, response_format=reply_format)
    reply = writer.invoke([SystemMessage(SYSTEM_PROMPT), HumanMessage(posting + task)]).text
    try:
        answer = json.loads(reply)
    except ValueError:
        answer = None
    # Only possible if the reply was cut short, or the server ignored the schema.
    if not isinstance(answer, dict) or not answer.keys() >= set(schema["required"]):
        raise ValueError(f"The model's reply couldn't be used: {reply[:200]!r}")
    return answer


def build_graph(model: BaseChatModel, checkpointer: BaseCheckpointSaver | None = None) -> CompiledStateGraph:
    def rank(state: ResumeState) -> ResumeState:
        bullets = state["resume"].bullets()
        ids = ask(model, state["job"], RANK.format(bullets=describe(bullets)), order_schema(bullets))["ids"]
        left = {bullet.id: bullet for bullet in bullets}
        # pop, so a bullet listed twice only counts the first time. Any the model left out go last.
        ordered = [left.pop(id) for id in ids if id in left]
        return {"ranked": [Choice(bullet, bullet.text) for bullet in (*ordered, *left.values())]}

    def reword(state: ResumeState) -> ResumeState:
        job, ranked = state["job"], state["ranked"]
        top = [choice.bullet for choice in ranked[:REWORD_TOP]]
        rewrites = ask(model, job, REWORD.format(bullets=describe(top)), rewrites_schema(top))
        tools = state["resume"].all_tools()
        # The whole posting, not the shortened one: a word is borrowed wherever it came from.
        checked = [choose(bullet, rewrites[bullet.id]["text"], tools, job.description) for bullet in top]
        return {"ranked": checked + ranked[REWORD_TOP:]}

    def layout(state: ResumeState) -> ResumeState:
        return {"page": one_page(state["resume"], state["ranked"], state["job"].description)}

    builder = StateGraph(ResumeState)
    builder.add_node("rank", rank)
    builder.add_node("reword", reword)
    builder.add_node("layout", layout)
    builder.add_edge(START, "rank")
    builder.add_edge("rank", "reword")
    builder.add_edge("reword", "layout")
    builder.add_edge("layout", END)
    return builder.compile(checkpointer=checkpointer)
