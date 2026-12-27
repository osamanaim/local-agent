"""Makes a tailored resume for each of the newest jobs."""

import argparse
import hashlib
import re
import sys
from pathlib import Path

from local_agent import config, jobs
from local_agent.agents.resume import build_graph
from local_agent.agents.resume.checks import Choice
from local_agent.agents.resume.facts import FactsError, load
from local_agent.agents.resume.layout import Page
from local_agent.jobs import Job, JobsError
from local_agent.latex import LatexError
from local_agent.llm import ModelError, get_model


def run() -> None:
    parser = argparse.ArgumentParser(description="Make a tailored one-page resume for each of the newest jobs.")
    parser.add_argument("--limit", type=int, default=5, help="how many jobs (default: 5)")
    parser.add_argument("--id", action="append", help="make this job's resume instead; can be repeated")
    args = parser.parse_args()

    try:
        resume = load(config.RESUME_PATH)
        todo = jobs.by_id(args.id) if args.id else jobs.recent(args.limit)
    except (FactsError, JobsError) as error:
        sys.exit(str(error))

    graph = build_graph(get_model())
    failed = unrecorded = 0
    for number, job in enumerate(todo, 1):
        print(f"\n[{number}/{len(todo)}] {job.title} at {job.company} (ID {job.id})", flush=True)
        try:
            page = graph.invoke({"job": job, "resume": resume})["page"]
        except ModelError as error:
            print(f"Couldn't get a reply from {config.LLM_BASE_URL}: {error}")
            sys.exit("Is the model server running? Start it with scripts/serve.sh")
        except (LatexError, ValueError) as error:
            # Something about this job. The next one may be fine.
            print(f"  Failed: {error}")
            failed += 1
            continue
        pdf = save(job, page) / "resume.pdf"
        print(f"  {summary(page)}\n  {pdf}")
        try:
            jobs.save_resume_path(job.id, pdf)
        except JobsError as error:
            print(f"  The resume is fine, but its path wasn't saved to the database: {error}")
            unrecorded += 1

    print(f"\n{len(todo) - failed} of {len(todo)} resumes made. Read each review.md before sending one.")
    if failed or unrecorded:
        sys.exit(1)


def save(job: Job, page: Page) -> Path:
    """Write the job's files, replacing those from an earlier run."""
    # Postings can share a company and title, and an ID can hold characters a folder name can't.
    unique = hashlib.sha256(job.id.encode()).hexdigest()[:8]
    folder = Path(config.RESUMES_DIR).expanduser() / f"{slug(job.company)}-{slug(job.title)}-{unique}"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "resume.pdf").write_bytes(page.pdf)
    (folder / "resume.tex").write_text(page.tex, encoding="utf-8")
    (folder / "review.md").write_text(review(job, page), encoding="utf-8")
    return folder


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower())[:40].strip("-") or "unknown"


def reworded(choice: Choice) -> bool:
    return choice.text != choice.bullet.text


def summary(page: Page) -> str:
    total = len(page.shown) + len(page.left_out)
    text = f"{len(page.shown)} of {total} bullets, {sum(map(reworded, page.shown))} reworded"
    if rejected := sum(bool(choice.rejected) for choice in page.shown):
        text += f", {rejected} kept as written because the rewrite failed a check"
    if not page.left_out:
        text += ". Every bullet fit, so add more to resume.yaml to give it a choice"
    return text


def review(job: Job, page: Page) -> str:
    """What to check before sending the resume."""
    lines = [f"# {job.title} at {job.company}", "", f"- Apply: {job.url}", f"- ID: {job.id}", f"- {summary(page)}"]
    lines += ["", "## On the resume, most relevant first", ""]
    for choice in page.shown:
        lines.append(f"- {choice.text}")
        if reworded(choice):
            lines.append(f"  - **Reworded.** You wrote: {choice.bullet.text}")
        if choice.rejected:
            lines.append(f"  - Kept as you wrote it. Rejected because {choice.reason}: {choice.rejected}")
    if page.left_out:
        lines += ["", "## Didn't fit", "", *(f"- {choice.bullet.text}" for choice in page.left_out)]
    return "\n".join(lines) + "\n"
