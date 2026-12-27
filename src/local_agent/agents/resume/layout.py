"""Lays the chosen bullets out as Jake's resume, on exactly one page."""

from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

from local_agent import latex
from local_agent.agents.resume.checks import Choice, mentions
from local_agent.agents.resume.facts import Contact, Resume
from local_agent.latex import escape

TEMPLATE = Path(__file__).with_name("template.tex")
BODY = "%%BODY%%"


@dataclass(frozen=True)
class Page:
    tex: str
    pdf: bytes
    shown: list[Choice]  # most relevant first
    left_out: list[Choice]


def one_page(resume: Resume, ranked: list[Choice], posting: str) -> Page:
    """The resume with as many of the top-ranked bullets as fit on one page."""

    def attempt(count: int) -> Page | None:
        shown = pick(resume, ranked, count)
        tex = document(resume, shown, posting)
        pdf = latex.compile_pdf(tex)
        if latex.page_count(pdf) > 1:
            return None
        return Page(tex, pdf, shown, [choice for choice in ranked if choice not in shown])

    if page := attempt(len(ranked)):
        return page
    best = attempt(0)
    if not best:
        raise ValueError("The resume is over a page even with one bullet per job. Shorten resume.yaml.")
    # `fits` bullets are known to fit and `too_many` are known not to.
    fits, too_many = 0, len(ranked)
    while too_many - fits > 1:
        middle = (fits + too_many) // 2
        if page := attempt(middle):
            best, fits = page, middle
        else:
            too_many = middle
    return best


def pick(resume: Resume, ranked: list[Choice], count: int) -> list[Choice]:
    """The top bullets, plus each job's best one, so no job is missing or empty."""
    keep = {choice.bullet.id for choice in ranked[:count]}
    for job in resume.experience:
        ids = {bullet.id for bullet in job.bullets}
        keep.add(next(choice.bullet.id for choice in ranked if choice.bullet.id in ids))
    return [choice for choice in ranked if choice.bullet.id in keep]


def document(resume: Resume, shown: list[Choice], posting: str) -> str:
    sections = [heading(resume.contact)]
    entries = [
        subheading(job.title, job.dates, job.company, job.location) + items(job.bullets, shown)
        for job in resume.experience
    ]
    sections.append(section("Experience", entries))
    # Unlike a job, a project with no bullets left is dropped.
    projects = [
        project_heading(project.name, project.tech, project.dates) + bullets
        for project in resume.projects
        if (bullets := items(project.bullets, shown))
    ]
    if projects:
        sections.append(section("Projects", projects))
    if groups := {name: group for name, group in resume.skills.items() if group}:
        sections.append(skills(groups, posting))
    if resume.education:
        entries = [subheading(e.school, e.location, e.degree, e.dates) for e in resume.education]
        sections.append(section("Education", entries))
    return TEMPLATE.read_text(encoding="utf-8").replace(BODY, "\n\n".join(sections))


def heading(contact: Contact) -> str:
    parts = [escape(contact.phone), link(f"mailto:{contact.email}", contact.email)]
    for site in (contact.linkedin, contact.github):
        if site:
            address = site.removeprefix("https://").removeprefix("http://").removeprefix("www.").rstrip("/")
            parts.append(link(f"https://{address}", address))
    return (
        "\\begin{center}\n"
        f"    \\textbf{{\\Huge \\scshape {escape(contact.name)}}} \\\\ \\vspace{{1pt}}\n"
        f"    \\small {' $|$ '.join(parts)}\n"
        "\\end{center}"
    )


def link(url: str, text: str) -> str:
    return f"\\href{{{escape(quote(url, safe=':/?=&@+%'))}}}{{\\underline{{{escape(text)}}}}}"


def section(title: str, entries: list[str]) -> str:
    return f"\\section{{{title}}}\n\\resumeSubHeadingListStart\n{chr(10).join(entries)}\n\\resumeSubHeadingListEnd"


def subheading(*fields: str) -> str:
    return "\\resumeSubheading" + "".join(f"{{{escape(field)}}}" for field in fields)


def project_heading(name: str, tech: list[str], dates: str) -> str:
    title = f"\\textbf{{{escape(name)}}}"
    if tech:
        title += f" $|$ \\emph{{{escape(', '.join(tech))}}}"
    return f"\\resumeProjectHeading{{{title}}}{{{escape(dates)}}}"


def items(bullets: list, shown: list[Choice]) -> str:
    """One entry's bullets that made it onto the page, most relevant first."""
    ids = {bullet.id for bullet in bullets}
    lines = [f"  \\resumeItem{{{escape(choice.text)}}}" for choice in shown if choice.bullet.id in ids]
    if not lines:
        return ""
    return "\n".join(["\n\\resumeItemListStart", *lines, "\\resumeItemListEnd"])


def skills(groups: dict[str, list[str]], posting: str) -> str:
    """Skills by category, with those the posting names first."""
    lines = []
    for name, group in groups.items():
        # sorted() keeps the user's order among equals.
        ordered = sorted(group, key=lambda skill: not mentions(posting, skill))
        lines.append(f"  \\textbf{{{escape(name)}}}{{: {escape(', '.join(ordered))}}}")
    return (
        "\\section{Technical Skills}\n\\begin{itemize}[leftmargin=0.15in, label={}]\n\\small{\\item{\n"
        + " \\\\\n".join(lines)
        + "\n}}\n\\end{itemize}"
    )
