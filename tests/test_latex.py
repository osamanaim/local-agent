import shutil
import subprocess
from io import BytesIO

import pytest
from pypdf import PdfReader

from local_agent import latex
from local_agent.agents.resume.checks import Choice
from local_agent.agents.resume.facts import Resume
from local_agent.agents.resume.layout import one_page


def test_escapes_special_characters():
    assert latex.escape(r"50% of A&B_c #1 $5 {x} ~ ^ \input") == (
        r"50\% of A\&B\_c \#1 \$5 \{x\} \textasciitilde{} \textasciicircum{} \textbackslash{}input"
    )
    assert latex.escape('the "best" one') == "the “best” one"


def test_missing_tectonic_says_how_to_install_it(monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(latex.LatexError, match="brew install tectonic"):
        latex.compile_pdf("")


def test_slow_and_failed_runs_are_errors(monkeypatch):
    def slow(command, **kwargs):
        raise subprocess.TimeoutExpired(command, 1)

    monkeypatch.setattr(subprocess, "run", slow)
    with pytest.raises(latex.LatexError, match="didn't finish"):
        latex.compile_pdf("")

    failed = subprocess.CompletedProcess([], 1, stdout="", stderr="error: undefined thing")
    monkeypatch.setattr(subprocess, "run", lambda *args, **kwargs: failed)
    with pytest.raises(latex.LatexError, match="undefined thing"):
        latex.compile_pdf("")


@pytest.mark.skipif(not shutil.which("tectonic"), reason="needs tectonic")
def test_real_pdf_is_one_page_and_can_be_read_back():
    """Applicant tracking systems read the text, so what goes in has to come out."""
    special = "Cut R&D costs 50% with C++ and the team’s C# tools_v2 for $5 at #1 Café \\ {x}"
    filler = [f"Number {n} of many bullets that are long enough to take up a whole line of the page" for n in range(60)]
    job = {"company": "A&B", "title": "Engineer", "location": "Remote", "dates": "2020 -- Present"}
    resume = Resume.model_validate({
        "contact": {"name": "Zoë Example", "phone": "555-0100", "email": "zoe_e@example.com", "linkedin": "linkedin.com/in/zoe_e"},
        "education": [{"school": "State", "location": "Austin, TX", "degree": "BS", "dates": "2016 -- 2020"}],
        "experience": [job | {"bullets": [special, *filler]}],
        "projects": [{"name": "Chess", "tech": ["C++"], "bullets": ["Made a chess game"]}],
        "skills": {"Languages": ["C++", "C#"]},
    })  # fmt: skip

    page = one_page(resume, [Choice(bullet, bullet.text) for bullet in resume.bullets()], "")

    pdf = PdfReader(BytesIO(page.pdf))
    assert len(pdf.pages) == 1
    assert 20 < len(page.shown) < 60  # full, but not everything
    text = " ".join(pdf.pages[0].extract_text().split())
    for expected in ("Zoë Example", "zoe_e@example.com", special, "2020 – Present", "Languages: C++, C#"):
        assert expected in text
    links = {note.get_object()["/A"]["/URI"] for note in pdf.pages[0]["/Annots"]}
    assert links == {"mailto:zoe_e@example.com", "https://linkedin.com/in/zoe_e"}
