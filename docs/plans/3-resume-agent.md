# Plan 3: resume agent

Implemented, with these changes after trying it on the real model and 5 real postings:

- **Two requests per job, not one.** Asked to rank and reword together, Qwen3-8B copied every bullet unchanged. It now ranks first, then rewords the top 8. This is also faster.
- **Two more checks.** A rewrite can't drop a number, or use the posting's words unless they're in the bullet or its `tech` list. Without the second one, false claims like "hardware software integration testing" got through.
- **No `fontspec`.** tectonic already uses a Unicode font, so the curly quote survives without it.
- **A page holds about 25 bullets**, so 20 in total is too few to give a choice.

## Context

`jobs.db` holds about 4,100 job postings, and tailoring a resume to each by hand doesn't scale. This adds a second agent, `src/local_agent/agents/resume/`, that turns a posting plus your own facts into a one-page PDF in Jake's resume format. The first iteration covers 5 jobs, to be judged and tweaked before running more.

Decided:

- Your facts live in a new, gitignored `resume.yaml` in this repo. I pre-fill it with the 5 bullets and 10 skills from `profile.yaml`, and **you fill in the rest before the first run**.
- Jobs are the newest 5 that are Mid or Senior Level and Individual Contributor. As in `evaluate.py`, a blank value passes.
- The model may reword bullets. Code checks each rewrite and falls back to your wording.

Assumed:

- Results go to files. (Added later: the PDF's path is also saved in the job's `resume_points`.)
- It's a separate command, not a chat tool, for now.

## Approach

```
jobs.recent(5) ─► for each job:  rank (model) ─► reword (model) ─► layout (code + tectonic) ─► resumes/<job>/
```

**The model does two things:** rank your bullets by relevance to the posting, then suggest a rewording for the top 8. Code does everything else, so page length and layout never depend on an 8B model.

- **One page:** code binary-searches for the most top-ranked bullets that still compile to one page. Every job keeps at least its best bullet, so no employer disappears. Projects can drop out.
- **Order:** jobs stay in `resume.yaml` order (newest first). Bullets within a job follow the ranking. Skills named in the posting move to the front of their category, by text match.

## Changes

### 0. Fix `agents/chat/tools.py` first (separate commit)

Merge `0ee0a1e` left two `TOOLS` lists and dropped the `@tool` line on `list_jobs`. As a result, the chat agent has lost `read_journal`, and `tests/test_jobs.py` can't pass because `list_jobs` has no `.invoke`. Restore `@tool`, keep one `TOOLS` with all four tools, and remove the duplicate imports.

### 1. `src/local_agent/jobs.py` (new boundary module)

The resume agent's only access to `jobs.db`, opened with `mode=ro` as `list_jobs` does, except to save a resume's path.

- `recent(limit=5) -> list[Job]`: the filters above, non-empty description, `ORDER BY record_created_date DESC`.
- `by_id(ids) -> list[Job]`: reruns the same jobs after a tweak, since the scraper keeps adding newer ones.

### 2. `src/local_agent/latex.py` (new boundary module)

The only module that knows `tectonic` (0.17.0, already installed).

- `escape(text)` for LaTeX special characters.
- `compile_pdf(tex) -> bytes` runs `tectonic --untrusted` in a temp folder with a timeout. It raises `LatexError` with the last lines of output, or says how to install tectonic if it's missing.
- `page_count(pdf) -> int` using `pypdf`.

### 3. `src/local_agent/agents/resume/` (new)

| File | Contents |
| --- | --- |
| `graph.py` | `build_graph(model, checkpointer=None)`: `START → rank → reword → layout → END` |
| `prompts.py` | Rank every bullet; reword the top ones using only their own words and `tech` |
| `facts.py` | Pydantic models and `load()` for `resume.yaml`. Lists every blank required field, so a half-filled resume is never generated |
| `checks.py` | `problem(bullet, rewrite) -> str \| None` |
| `layout.py` | Builds the LaTeX body and runs the one-page search |
| `template.tex` | Jake's preamble and macros ([jakegut/resume](https://github.com/jakegut/resume), MIT, notice kept) |

**`rank`** and **`reword`** call `model.bind(temperature=0, response_format=<JSON schema>)`, with bullet IDs as an enum so it can't make one up. Long postings keep their first 8,000 and last 4,000 characters, as in `evaluate.py`. Bullets the model leaves out go last with their original wording.

**`checks.problem`** rejects a rewrite that:

- adds or drops a number or a size word ("millions")
- names a tool or product that isn't in the original or in that bullet's own `tech` list. This is stricter than checking your overall skills, because claiming Go on a project that didn't use it is also false
- adds or drops a leadership claim (led, managed, owned, architected, spearheaded...)
- uses a word from the posting that isn't in the original or its `tech` list, other than ordinary ones like "using"
- is more than 1.5 times as long as the original and its `tech` list together

**`template.tex`** leaves out `\input{glyphtounicode}` and `\pdfgentounicode=1`. They only work in pdfTeX, and tectonic is XeTeX-based.

### 4. `src/local_agent/interfaces/resumes.py` (new) and `pyproject.toml`

```bash
uv run local-agent-resumes                 # newest 5 matching jobs
uv run local-agent-resumes --limit 1
uv run local-agent-resumes --id <object_id> [--id ...]
```

Each job writes to `resumes/<company>-<title>-<short hash of the ID>/`, replacing any earlier run:

- `resume.pdf` and `resume.tex`
- `review.md`: the apply link, each bullet's original next to its rewrite, rejected rewrites with the reason, and bullets that didn't fit

If one job fails (unusable reply or LaTeX error), the run reports it and continues. `llm.ModelError` stops the run with the same "is the server running?" hint as the CLI. If every bullet fits with room to spare, it says so.

Run `uv add pydantic pyyaml pypdf`.

### 5. Settings and docs

- `config.py`, `.env.example`: `RESUME_PATH` (default `resume.yaml`) and `RESUMES_DIR` (default `resumes`).
- `.gitignore`: `/resume.yaml` and `/resumes/`, which hold your phone number and email.
- `resume.example.yaml`: a blank, commented version, committed.
- `docs/plans/3-resume-agent.md`: this plan.
- `README.md` and `CLAUDE.md`: the command, the new modules, and that batch frontends call the graph directly while chat frontends use `stream_reply`.

## `resume.yaml`

```yaml
contact: {name: , phone: , email: , linkedin: , github: }   # last two optional
education:
  - {school: , location: , degree: , dates: }
experience:            # newest first
  - company:
    title:
    location:
    dates:
    bullets:
      - text: "Led the team’s front-end implementation of tokenization to secure customer private data in transit."
        tech: []       # tools and other terms that are true of this bullet, which a rewrite may use
projects: []           # optional: name, tech, dates, bullets
skills:
  Languages: [Python, SQL, Java, Go, TypeScript]
  Frameworks: [Spring Boot]
  Cloud: [AWS, Kubernetes]
  Databases: [MongoDB, Redis]
```

I'll put all 5 existing bullets under one job, so move any that belong elsewhere. Five bullets leave most of the page empty and nothing to choose between. A page holds about 25, so aim for more than that in total.

## Tests

Offline, reusing `FakeModel` and `Replies` from `tests/test_chat.py`. `FakeModel` already works with `.bind(response_format=...)`.

- `test_resume_checks.py`: each rejection rule, plus rewrites that should pass.
- `test_resume.py`: a rejected rewrite falls back to the original; omitted and repeated IDs are handled; the search keeps the most bullets that fit; every job keeps one bullet; blank fields are all listed; one failed job doesn't stop the batch.
- `test_job_postings.py`: filters, order, limit, `by_id`, and a missing database isn't created.
- `test_latex.py`: escaping, plus one real compile (skipped without tectonic) that checks for one page and that `’`, `&`, `%` and `C++` can be read back from the PDF, as applicant tracking systems need.

## Verify

1. `uv run pytest`, including `test_jobs.py`.
2. Start `uv run local-agent` and confirm the journal tool works again.
3. Fill in `resume.yaml`, start `scripts/serve.sh`, and run `uv run local-agent-resumes --limit 1`. The first compile downloads LaTeX packages, so it needs a connection.
4. Compare the PDF with Jake's sample: header, section rules, spacing, one full page.
5. Run all 5. Read each `review.md` for rewrites that overstate something, and check that different postings give different bullet choices.
6. Tweak the prompt or checks, and rerun the same jobs with `--id`.

## Known limits

- The checks catch invented numbers, tools, leadership claims and words copied from the posting, not every exaggeration. **Read `review.md` before sending a resume.**
- The model orders the first few bullets well, then tends to list the rest in file order. Which bullets drop off a full page is therefore less considered than which come first.
- Near-duplicate postings each take a slot. Two of the first 5 were "Technical Architect" at HCL.
- The seniority and role filters are copied from `profile.yaml`, so a change there has to be made in `jobs.py` too.
- The chat agent's `list_jobs` keeps its own query, which returns the first 5 rows and not the newest. Moving it to `jobs.py` is a sensible follow-up.
