import json
import sys

import httpx
import openai
import pytest
from langchain_core.messages import AIMessage
from test_chat import FakeModel, Replies

from local_agent import config, jobs, latex
from local_agent.agents.resume import build_graph
from local_agent.agents.resume.checks import Choice
from local_agent.agents.resume.facts import FactsError, Resume, load
from local_agent.agents.resume.layout import document, one_page, pick
from local_agent.agents.resume.graph import REWORD_TOP, shorten
from local_agent.interfaces import resumes
from local_agent.jobs import Job

FACTS = {
    "contact": {"name": "Ada Example", "phone": 5550100, "email": "ada_e@example.com", "github": "https://github.com/ada/"},
    "experience": [
        {
            "company": "New Co", "title": "Engineer", "location": "Remote", "dates": "2022 -- Present",
            "bullets": ["Built the payments service", "Fixed the login page", "Wrote the user guide"],
        },
        {"company": "Old Co", "title": "Developer", "location": "Austin, TX", "dates": 2020, "bullets": ["Tested the app"]},
    ],
    "projects": [{"name": "Chess", "tech": ["Go"], "bullets": ["Made a chess game"]}],
    "skills": {"Languages": ["Python", "Go", "SQL"], "Unused": []},
}  # fmt: skip
JOB = Job("id/1", "Senior Engineer", "Acme & Co", "https://example.com/apply", "We use Go and SQL.")


@pytest.fixture
def resume():
    return Resume.model_validate(FACTS)


def order(*ids):
    """The model's first reply for a job."""
    return AIMessage(json.dumps({"ids": ids}))


def rewrites(**texts):
    """Its second. Bullets that aren't given come back as nothing, and so keep the user's wording."""
    texts = {f"b{n}": "" for n in range(1, 6)} | texts
    return AIMessage(json.dumps({id: {"terms": [], "text": text} for id, text in texts.items()}))


def ranked(resume, *ids):
    bullets = {bullet.id: bullet for bullet in resume.bullets()}
    return [Choice(bullets[id], bullets[id].text) for id in ids]


@pytest.fixture
def room_for(monkeypatch):
    """Fake the PDF step. A document with more bullets than there's room for has two pages."""

    def set_room(bullets):
        monkeypatch.setattr(latex, "compile_pdf", lambda tex: tex.encode())
        # The template defines \resumeItem once and uses it once more in \resumeSubItem.
        monkeypatch.setattr(latex, "page_count", lambda pdf: 1 + (pdf.count(b"  \\resumeItem{") > bullets))

    return set_room


def ids(choices):
    return [choice.bullet.id for choice in choices]


# Facts


def test_loads_plain_and_detailed_bullets(tmp_path):
    path = tmp_path / "resume.yaml"
    path.write_text(json.dumps(FACTS))  # JSON is valid YAML
    resume = load(str(path))
    assert [(b.id, b.text) for b in resume.bullets()][3:] == [("b4", "Tested the app"), ("b5", "Made a chess game")]
    assert resume.experience[1].dates == "2020"


def test_every_blank_is_listed(tmp_path):
    path = tmp_path / "resume.yaml"
    path.write_text("contact: {name: , phone: 1, email: a@b.c}\nexperience:\n  - {company: X, title: , location: Y, dates: Z, bullets: [ok, ]}\n")
    with pytest.raises(FactsError) as error:
        load(str(path))
    assert "contact, name: is blank" in str(error.value)
    assert "experience 1, title: is blank" in str(error.value)


def test_misspelled_key_and_missing_file_are_errors(tmp_path):
    path = tmp_path / "resume.yaml"
    path.write_text(json.dumps(FACTS | {"skill": {}}))
    with pytest.raises(FactsError, match="skill"):
        load(str(path))
    with pytest.raises(FactsError, match="resume.example.yaml"):
        load(str(tmp_path / "nope.yaml"))


def test_example_file_only_needs_filling_in():
    with pytest.raises(FactsError) as error:
        load("resume.example.yaml")
    problems = str(error.value).splitlines()[1:]
    assert problems and all(problem.endswith("is blank") for problem in problems)


# Ranking and rewording


def tailor(resume, *replies):
    return build_graph(FakeModel(messages=Replies(*replies))).invoke({"job": JOB, "resume": resume})["ranked"]


def test_ranking_handles_repeated_and_omitted_bullets(resume, room_for):
    room_for(5)
    result = tailor(resume, order("b5", "b2", "b5", "b9"), rewrites(b5="Developed a chess game"))
    assert ids(result) == ["b5", "b2", "b1", "b3", "b4"]
    assert result[0].text == "Developed a chess game"
    assert result[2].text == "Built the payments service"


def test_only_the_top_bullets_are_reworded(room_for):
    room_for(99)
    count = REWORD_TOP + 2
    job = FACTS["experience"][0] | {"bullets": [f"Built part {n}" for n in range(1, count + 1)]}
    resume = Resume.model_validate(FACTS | {"experience": [job], "projects": []})
    names = [f"b{n}" for n in range(1, count + 1)]
    result = tailor(resume, order(*names), rewrites(**{f"b{n}": f"Developed part {n}" for n in range(1, count + 1)}))
    assert [choice.text.split()[0] for choice in result] == ["Developed"] * REWORD_TOP + ["Built"] * 2


@pytest.mark.parametrize("bad", ["not json", "[]", "{}", '{"id": 1}'])
def test_unusable_reply_is_an_error(resume, bad):
    with pytest.raises(ValueError, match="couldn't be used"):
        tailor(resume, AIMessage(bad))
    with pytest.raises(ValueError, match="couldn't be used"):
        tailor(resume, order("b1"), AIMessage(bad))


def test_long_posting_keeps_its_start_and_end():
    text = shorten("a" * 9000 + "b" * 9000)
    assert text.startswith("a" * 8000) and text.endswith("b" * 4000) and len(text) < 12_100
    assert shorten("short") == "short"


# Layout


@pytest.mark.parametrize("room", [2, 3, 4, 5])
def test_keeps_as_many_top_bullets_as_fit(resume, room_for, room):
    room_for(room)
    page = one_page(resume, ranked(resume, "b5", "b1", "b2", "b3", "b4"), "")
    # b1 and b4 are their jobs' best bullets, so they always stay.
    assert ids(page.shown) == {2: ["b1", "b4"], 3: ["b5", "b1", "b4"], 4: ["b5", "b1", "b2", "b4"]}.get(
        room, ["b5", "b1", "b2", "b3", "b4"]
    )
    assert len(page.shown) + len(page.left_out) == 5


def test_too_long_for_a_page_is_an_error(resume, room_for):
    room_for(1)
    with pytest.raises(ValueError, match="Shorten resume.yaml"):
        one_page(resume, ranked(resume, "b1", "b2", "b3", "b4", "b5"), "")


def test_document_has_the_facts_in_order(resume):
    tex = document(resume, pick(resume, ranked(resume, "b2", "b1", "b3", "b4", "b5"), 2), JOB.description)
    assert tex.index("New Co") < tex.index("Fixed the login") < tex.index("Built the payments") < tex.index("Old Co")
    assert "\\section{Projects}" not in tex  # its only bullet was left out
    assert "\\section{Education}" not in tex  # none given
    assert "{: Go, SQL, Python}" in tex  # the posting's skills first
    assert "Unused" not in tex
    assert "\\href{https://github.com/ada}{\\underline{github.com/ada}}" in tex


def test_education_comes_last(resume):
    school = {"school": "State", "location": "Austin, TX", "degree": "BS", "dates": "2016 -- 2020"}
    resume = Resume.model_validate(FACTS | {"education": [school]})
    tex = document(resume, ranked(resume, "b1", "b2", "b3", "b4", "b5"), "")
    sections = [line for line in tex.splitlines() if line.startswith("\\section{")]
    assert sections == [f"\\section{{{name}}}" for name in ("Experience", "Projects", "Technical Skills", "Education")]


# The whole run


@pytest.fixture
def saved_paths(monkeypatch):
    """Stands in for the database: the path saved for each job ID."""
    paths = {}
    monkeypatch.setattr(jobs, "save_resume_path", paths.__setitem__)
    return paths


@pytest.fixture
def run(tmp_path, monkeypatch, room_for, saved_paths):
    def run(*replies, todo):
        room_for(3)
        facts = tmp_path / "resume.yaml"
        facts.write_text(json.dumps(FACTS))
        monkeypatch.setattr(config, "RESUME_PATH", str(facts))
        monkeypatch.setattr(config, "RESUMES_DIR", str(tmp_path / "out"))
        monkeypatch.setattr(jobs, "recent", lambda limit: todo[:limit])
        monkeypatch.setattr(resumes, "get_model", lambda: FakeModel(messages=Replies(*replies)))
        monkeypatch.setattr(sys, "argv", ["local-agent-resumes"])
        resumes.run()

    return run


def test_writes_the_resume_and_a_review(run, tmp_path, saved_paths):
    answer = rewrites(b1="Developed the payments service", b2="Fixed the login page in Kafka")
    run(order("b1", "b2", "b4"), answer, todo=[JOB])

    (folder,) = (tmp_path / "out").iterdir()
    assert folder.name.startswith("acme-co-senior-engineer-")
    assert sorted(file.name for file in folder.iterdir()) == ["resume.pdf", "resume.tex", "review.md"]
    assert saved_paths == {JOB.id: folder / "resume.pdf"}
    review = (folder / "review.md").read_text()
    assert "https://example.com/apply" in review
    assert "- Developed the payments service\n  - **Reworded.** You wrote: Built the payments service" in review
    assert "- Fixed the login page\n  - Kept as you wrote it." in review and "Kafka" in review
    assert "## Didn't fit\n\n- Wrote the user guide\n- Made a chess game" in review
    assert "Kafka" not in (folder / "resume.tex").read_text()


def test_one_failed_job_doesnt_stop_the_rest(run, tmp_path, capsys, saved_paths):
    second = Job("id2", "Engineer", "Other", "url", "text")
    with pytest.raises(SystemExit) as exit:
        run(AIMessage("not json"), order(), rewrites(), todo=[JOB, second])
    assert exit.value.code == 1
    assert [folder.name[:14] for folder in (tmp_path / "out").iterdir()] == ["other-engineer"]
    assert "1 of 2 resumes made" in capsys.readouterr().out
    assert list(saved_paths) == ["id2"]  # nothing is saved for the one that failed


def test_an_unsaved_path_is_reported_but_doesnt_stop_the_rest(run, tmp_path, monkeypatch, capsys):
    def locked(id, pdf):
        raise jobs.JobsError("database is locked")

    monkeypatch.setattr(jobs, "save_resume_path", locked)
    second = Job("id2", "Engineer", "Other", "url", "text")
    with pytest.raises(SystemExit) as exit:
        run(order(), rewrites(), order(), rewrites(), todo=[JOB, second])
    assert exit.value.code == 1
    assert len(list((tmp_path / "out").iterdir())) == 2
    assert capsys.readouterr().out.count("wasn't saved to the database: database is locked") == 2


def test_model_failure_stops_the_run(run, tmp_path):
    down = openai.APIConnectionError(request=httpx.Request("POST", "http://localhost"))
    with pytest.raises(SystemExit, match="scripts/serve.sh"):
        run(down, order(), rewrites(), todo=[JOB, JOB])
    assert not (tmp_path / "out").exists()


def test_graph_gives_the_model_the_posting_and_every_bullet(room_for):
    room_for(5)
    seen = []

    class Watching(FakeModel):
        def _generate(self, messages, *args, **kwargs):
            seen.append((messages[-1].text, kwargs["response_format"]["json_schema"]["schema"]["properties"]))
            return super()._generate(messages, *args, **kwargs)

    facts = FACTS | {"projects": [{"name": "Chess", "bullets": [{"text": "Made a chess game", "tech": ["Go", "CI"]}]}]}
    resume = Resume.model_validate(facts)
    build_graph(Watching(messages=Replies(order(), rewrites()))).invoke({"job": JOB, "resume": resume})

    (rank_prompt, rank_schema), (reword_prompt, reword_schema) = seen
    for prompt in (rank_prompt, reword_prompt):
        assert "We use Go and SQL." in prompt and "[b5] Made a chess game [Go, CI]" in prompt
    names = ["b1", "b2", "b3", "b4", "b5"]
    assert rank_schema["ids"]["items"]["enum"] == names and list(reword_schema) == names
