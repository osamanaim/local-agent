"""Checks a reworded bullet against the user's own. No model involved.

These catch invented numbers, tools, leadership and claims copied from the posting, not every exaggeration.
"""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from os.path import commonprefix

from local_agent.agents.resume.facts import Bullet, clean

MAX_GROWTH = 1.5

# "0%", "$1,200", "50K+", "3x". Digits inside a name, like "S3", are left to the tool check.
NUMBER = re.compile(r"(?<![\w.])\$?\d+(?:[.,]\d+)*(?:\s?%|[kmbx]\b)?\+?", re.IGNORECASE)
SIZE = re.compile(
    r"\b(?:hundred|thousand|million|billion|dozen|double|triple|quadruple|half|halve|"
    r"two|three|four|five|six|seven|eight|nine|ten)[sd]?\b",
    re.IGNORECASE,
)
LEADERSHIP = re.compile(
    r"\b(?:led|leading|managed|managing|owned|owning|architected|architecting|spearheaded|spearheading|"
    r"directed|directing|headed|heading|oversaw|overseeing|supervised|supervising|mentored|mentoring|"
    r"founded|pioneered)\b",
    re.IGNORECASE,
)
WORD = re.compile(r"[^\W_][\w+#.]*")
# Words that claim nothing on their own, so it doesn't matter if the posting uses them too. So do all of 3 letters or fewer.
ORDINARY = set(
    "with from that this these which where when while into onto across through between within over under after before "
    "during their them they each every more most other such than then also both using used uses utilizing leveraging "
    "time timely based including part process processes "
    "built building developed developing created creating wrote writing implemented implementing added adding "
    "improved improving reduced reducing increased increasing delivered delivering moved moving fixed fixing "
    "replaced replacing identified identifying resolved resolving ensured ensuring enabled enabling "
    "provided providing completed completing helped helping made making".split()
)


@dataclass(frozen=True)
class Choice:
    """A bullet and the wording that goes on the resume."""

    bullet: Bullet
    text: str
    rejected: str = ""  # a rewrite that failed a check
    reason: str = ""


def choose(bullet: Bullet, rewrite: str, tools: Iterable[str], posting: str) -> Choice:
    """The rewrite if it passes the checks, otherwise the user's own wording."""
    rewrite = clean(rewrite)
    if reason := problem(bullet, rewrite, tools, posting):
        return Choice(bullet, bullet.text, rewrite, reason)
    return Choice(bullet, rewrite)


def problem(bullet: Bullet, rewrite: str, tools: Iterable[str] = (), posting: str = "") -> str | None:
    """Why a rewrite can't be used, or None if it can. tools are all those the user has listed."""
    if not rewrite:
        return "it's empty"
    # Naming the bullet's own tools is what a rewrite is for, so they count towards its length.
    if len(rewrite) > MAX_GROWTH * len(" ".join([bullet.text, *bullet.tech])):
        return "it's much longer than the original"
    for pattern, kind in ((NUMBER, "a number"), (SIZE, "a number"), (LEADERSHIP, "a leadership claim")):
        before, after = found(pattern, bullet.text), found(pattern, rewrite)
        if after - before:
            return f"it adds {kind}: {', '.join(sorted(after - before))}"
        if before - after:
            return f"it leaves out {kind}: {', '.join(sorted(before - after))}"
    if added := added_tools(bullet, rewrite, tools):
        return f"it adds a name that isn't in the original: {', '.join(added)}"
    if added := borrowed(bullet, rewrite, posting):
        return f"it borrows from the posting: {', '.join(added)}"
    return None


def found(pattern: re.Pattern, text: str) -> set[str]:
    matches = {re.sub(r"\s", "", match).lower() for match in pattern.findall(text)}
    # "halved" and "by half" say the same.
    return {"half" if match.startswith("hal") else match for match in matches}


def added_tools(bullet: Bullet, rewrite: str, tools: Iterable[str]) -> list[str]:
    # One entry per line, so that two of them side by side don't read as a third.
    source = "\n".join([bullet.text, *bullet.tech])
    # Tools the user has listed are found however they are capitalized.
    added = [tool for tool in tools if mentions(rewrite, tool) and not mentions(source, tool)]
    # Anything else is spotted by how it's written: "Kafka", "CI", "Node.js", "S3".
    known = {singular(word) for word in words(source)}
    for index, word in enumerate(words(rewrite)):
        # The first word is capitalized anyway, so it only counts if there's more to it.
        looks_like_a_name = re.search(r"[A-Z\d+#.]", word[1:] if index == 0 else word)
        if looks_like_a_name and singular(word) not in known:
            added.append(word)
    return list(dict.fromkeys(added))


def borrowed(bullet: Bullet, rewrite: str, posting: str) -> list[str]:
    """Words the rewrite took from the posting, which are claims the user never made, like "hardware testing"."""
    source = words("\n".join([bullet.text, *bullet.tech]).lower())
    asked_for = {singular(word) for word in words(posting)}
    added = [
        word
        for word in words(rewrite.lower())
        if len(word) > 3
        and word not in ORDINARY
        and singular(word) in asked_for
        and not any(same_root(word, own) for own in source)
    ]
    return list(dict.fromkeys(added))


def same_root(a: str, b: str) -> bool:
    """Whether two words are forms of one, like "deploy" and "deployment". "requests" and "requirements" aren't."""
    return a == b or len(commonprefix([a, b])) >= max(4, min(len(a), len(b)) - 2)


def words(text: str) -> list[str]:
    return [word.rstrip(".") for word in WORD.findall(text)]


def singular(word: str) -> str:
    return word.lower().removesuffix("s")


def mentions(text: str, name: str) -> bool:
    """Whether text contains a name as a whole word. Short names must match in case, so "go" isn't "Go"."""
    flags = 0 if len(name) <= 3 else re.IGNORECASE
    return bool(re.search(rf"(?<![\w+#]){re.escape(name)}(?![\w+#])", text, flags))
