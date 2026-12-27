import importlib

import pytest
from langchain_core.messages import AIMessage, ToolCall

from local_agent import config, telegram
from local_agent.service import stream_reply
from test_chat import fake_graph, messages


def post_call(*texts):
    calls = [ToolCall(name="post_to_telegram", args={"text": t}, id=t) for t in texts]
    return AIMessage("", tool_calls=calls)


@pytest.fixture
def sent(monkeypatch):
    """Telegram is replaced by a list of what was posted."""
    posted = []
    monkeypatch.setattr(config, "TELEGRAM_BOT_TOKEN", "123:secret")
    monkeypatch.setattr(config, "TELEGRAM_CHANNEL", "@test")
    monkeypatch.setattr(telegram, "post", lambda text: posted.append(text) or "ok")
    return posted


def test_posts_without_asking_by_default(sent):
    graph = fake_graph(post_call("A"), AIMessage("done"))

    def approve(request):
        raise AssertionError("shouldn't ask")

    assert "".join(stream_reply(graph, "post A", "t1", approve)) == "done"
    assert sent == ["A"]


@pytest.mark.parametrize("approved", [set(), {"A"}, {"B"}, {"A", "B"}])
def test_sends_exactly_the_approved_posts_once(sent, monkeypatch, approved):
    monkeypatch.setattr(config, "TELEGRAM_REQUIRE_APPROVAL", True)
    graph = fake_graph(post_call("A", "B"), AIMessage("done"))

    reply = "".join(stream_reply(graph, "post A and B", "t1", lambda r: r["text"] in approved))

    assert reply == "done"
    assert sorted(sent) == sorted(approved)
    assert [m.type for m in messages(graph, "t1")] == ["human", "ai", "tool", "tool", "ai"]


def test_nothing_is_sent_without_an_approver(sent, monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_REQUIRE_APPROVAL", True)
    graph = fake_graph(post_call("A"), AIMessage("ok, not posted"))

    assert "".join(stream_reply(graph, "post A", "t1")) == "ok, not posted"
    assert sent == []
    assert "declined" in messages(graph, "t1")[2].text


def test_bad_text_is_rejected_before_asking(sent, monkeypatch):
    monkeypatch.setattr(config, "TELEGRAM_REQUIRE_APPROVAL", True)
    graph = fake_graph(post_call(" "), AIMessage("couldn't post"))

    def approve(request):
        raise AssertionError("shouldn't ask")

    list(stream_reply(graph, "post nothing", "t1", approve))
    assert sent == []
    assert messages(graph, "t1")[2].status == "error"


@pytest.fixture
def reload_config():
    yield lambda: importlib.reload(config)
    importlib.reload(config)


@pytest.mark.parametrize(
    ("value", "expected"),
    [("", False), ("false", False), ("False", False), ("true", True), ("ture", True), ("1", True)],
)
def test_only_blank_or_false_turns_approval_off(monkeypatch, reload_config, value, expected):
    monkeypatch.setenv("TELEGRAM_REQUIRE_APPROVAL", value)
    assert reload_config().TELEGRAM_REQUIRE_APPROVAL is expected
