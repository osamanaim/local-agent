import pytest

from local_agent.agents.resume.checks import choose, mentions, problem
from local_agent.agents.resume.facts import Bullet

TOOLS = ["Go", "Python", "Spring Boot", "Redis"]


def bullet(text, tech=()):
    return Bullet(text=text, tech=list(tech))


@pytest.mark.parametrize(
    ("original", "rewrite"),
    [
        ("Built an API for payments", "Developed a payments API"),
        ("Cut failures to 0% by standardizing requests", "Reduced failures to 0% through standardized requests"),
        ("Saved hundreds of thousands per year", "Delivered savings of hundreds of thousands per year"),
        ("Led the front-end work", "Led front-end development"),
        ("Built REST APIs", "Built a REST API"),  # plural to singular
        ("Built a CI/CD pipeline", "Created a CI/CD pipeline"),
        ("Wrote services in Node.js", "Developed Node.js services"),
        ("Went live in 3 regions", "Decided to go live in 3 regions"),  # "go" isn't "Go"
        ("Added caching, which halved response time", "Added caching, cutting response time by half"),
    ],
)
def test_allows_a_rewrite_that_says_the_same(original, rewrite):
    assert problem(bullet(original), rewrite, TOOLS) is None


@pytest.mark.parametrize(
    ("original", "rewrite", "reason"),
    [
        ("Cut failures to 0%", "Cut failures by 40%", "adds a number: 40%"),
        ("Shipped 50K lines of code", "Shipped 50K+ lines of code", "adds a number: 50k+"),
        ("Saved money each year", "Saved $1,200 each year", "adds a number: $1,200"),
        ("Moved money for customers", "Moved money for millions of customers", "adds a number: millions"),
        ("Worked on the front end", "Led work on the front end", "leadership claim: led"),
        ("Helped new engineers", "Mentored new engineers", "leadership claim: mentored"),
        ("Built the payments service", "Built the payments service in Kafka", "original: Kafka"),
        ("Built the payments service", "Built the payments service with S3", "original: S3"),
        ("Built the payments service", "Built the payments service with CI/CD", "original: CI, CD"),
        # Listed tools are caught in lower case, or as the first word.
        ("Built the payments service", "Built the payments service in python", "original: Python"),
        ("Built the payments service", "Redis caching for the payments service", "original: Redis"),
        ("Built the payments service", "Built the payments service in Go", "original: Go"),
        ("Cut failures to 0% by standardizing requests", "Eliminated failures by standardizing requests", "leaves out a number: 0%"),
        ("Led the front-end work", "Worked on the front end", "leaves out a leadership claim: led"),
        ("Built it", "Built it carefully and thoroughly", "much longer"),
        ("Built it", "", "empty"),
    ],
)
def test_rejects_a_rewrite_that_adds_something(original, rewrite, reason):
    assert reason in problem(bullet(original), rewrite, TOOLS)


def test_a_bullets_own_tools_may_be_named_but_not_another_ones():
    service = bullet("Built the payments service for customers", tech=["Spring Boot"])
    assert problem(service, "Built the Spring Boot payments service", TOOLS) is None
    assert "Python" in problem(service, "Built the Python payments service", TOOLS)


def test_a_bullets_own_tools_dont_count_as_making_it_longer():
    pipeline = bullet("Set up a build pipeline", tech=["GitHub Actions", "continuous integration"])
    assert problem(pipeline, "Set up a continuous integration pipeline in GitHub Actions", TOOLS) is None


POSTING = "Hardware testing, verification artifacts, deployment, and requirements. We value integration testing."


@pytest.mark.parametrize(
    ("original", "rewrite", "words"),
    [
        # Both of these came from the real model.
        ("Wrote integration tests that caught 12 defects", "Wrote hardware integration tests that caught 12 defects", "hardware"),
        ("Developed an internal dashboard for staff", "Developed a verification artifacts dashboard for staff", "verification, artifacts"),
        ("Sent requests to the server", "Sent requirements to the server", "requirements"),
    ],
)
def test_rejects_words_borrowed_from_the_posting(original, rewrite, words):
    assert problem(bullet(original), rewrite, TOOLS, POSTING) == f"it borrows from the posting: {words}"
    # The user can say that they're true of this bullet.
    assert problem(bullet(original, tech=words.split(", ")), rewrite, TOOLS, POSTING) is None


@pytest.mark.parametrize(
    ("original", "rewrite"),
    [
        ("Cut deploy time from 40 minutes to 6", "Reduced deployment time from 40 minutes to 6"),
        ("Wrote integration tests for transfers", "Developed integration testing for transfers"),
        ("Moved services to containers", "Migrated services to containers"),  # new, but not from the posting
    ],
)
def test_allows_other_forms_of_the_users_words(original, rewrite):
    assert problem(bullet(original), rewrite, TOOLS, POSTING) is None


def test_a_rejected_rewrite_keeps_the_original():
    original = bullet("Built the payments service")

    rejected = choose(original, "Built the payments service in Go", TOOLS, "")
    assert rejected.text == original.text
    assert rejected.rejected == "Built the payments service in Go"
    assert "Go" in rejected.reason

    accepted = choose(original, "Developed the  payments\nservice", TOOLS, "")
    assert accepted.text == "Developed the payments service"
    assert not accepted.rejected


@pytest.mark.parametrize(
    ("text", "name", "expected"),
    [
        ("Experience with C++ required", "C++", True),
        ("Experience with C++ required", "C", False),
        ("JavaScript developer", "Java", False),
        ("a go-to person", "Go", False),
        ("typescript, react", "TypeScript", True),
    ],
)
def test_mentions_whole_names_only(text, name, expected):
    assert mentions(text, name) is expected
