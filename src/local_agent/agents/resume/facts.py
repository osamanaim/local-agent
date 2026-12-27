"""The user's own facts, from resume.yaml. A resume says nothing that isn't in here."""

from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field, ValidationError, model_validator


class FactsError(Exception):
    """resume.yaml is missing, malformed or not filled in."""


def clean(value: object) -> str:
    """One line of text. YAML reads "2020" as a number and a blank value as None."""
    # The resume font has no non-breaking hyphen, and would print nothing in its place.
    return "" if value is None else " ".join(str(value).replace("\u2011", "-").split())


def filled_in(value: object) -> str:
    if not (text := clean(value)):
        raise ValueError("is blank")
    return text


Text = Annotated[str, BeforeValidator(filled_in)]
OptionalText = Annotated[str, BeforeValidator(clean)]
# A key with nothing after it means an empty list.
Tools = Annotated[list[Text], BeforeValidator(lambda value: value or [])]


class Facts(BaseModel):
    # A misspelled key is an error, so nothing is left off the resume unnoticed.
    model_config = ConfigDict(extra="forbid")


class Bullet(Facts):
    text: Text
    tech: Tools = []  # tools a rewrite may name although the text doesn't
    id: str = ""  # set by Resume

    @model_validator(mode="before")
    @classmethod
    def from_text(cls, value: object) -> object:
        """Allow a bullet to be written as just its text."""
        return {"text": value} if value is None or isinstance(value, str) else value


class Contact(Facts):
    name: Text
    phone: Text
    email: Text
    linkedin: OptionalText = ""
    github: OptionalText = ""


class Education(Facts):
    school: Text
    location: Text
    degree: Text
    dates: Text


class Position(Facts):
    company: Text
    title: Text
    location: Text
    dates: Text
    bullets: list[Bullet] = Field(min_length=1)


class Project(Facts):
    name: Text
    tech: Tools = []
    dates: OptionalText = ""
    bullets: list[Bullet] = Field(min_length=1)


class Resume(Facts):
    contact: Contact
    education: Annotated[list[Education], BeforeValidator(lambda value: value or [])] = []
    experience: list[Position] = Field(min_length=1)
    projects: Annotated[list[Project], BeforeValidator(lambda value: value or [])] = []
    skills: Annotated[dict[str, Tools], BeforeValidator(lambda value: value or {})] = {}

    @model_validator(mode="after")
    def number_bullets(self) -> "Resume":
        for number, bullet in enumerate(self.bullets(), 1):
            bullet.id = f"b{number}"
        return self

    def bullets(self) -> list[Bullet]:
        return [bullet for entry in (*self.experience, *self.projects) for bullet in entry.bullets]

    def all_tools(self) -> set[str]:
        """Every tool named anywhere, for spotting one that a rewrite adds."""
        listed = [*self.skills.values(), *(b.tech for b in self.bullets()), *(p.tech for p in self.projects)]
        return {tool for tools in listed for tool in tools}


def load(path: str) -> Resume:
    try:
        data = yaml.safe_load(Path(path).expanduser().read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise FactsError(f"There is no {path}. Copy resume.example.yaml to {path} and fill it in.") from None
    except yaml.YAMLError as error:
        raise FactsError(f"{path} isn't valid YAML: {error}") from None
    try:
        return Resume.model_validate(data)
    except ValidationError as error:
        problems = [f"  {place(e['loc'])}: {e['msg'].removeprefix('Value error, ')}" for e in error.errors()]
        raise FactsError(f"{path} needs fixing:\n" + "\n".join(problems)) from None


def place(loc: tuple) -> str:
    """("experience", 0, "company") as "experience 1, company"."""
    text = ""
    for part in loc:
        text += f" {part + 1}" if isinstance(part, int) else f", {part}"
    return text.removeprefix(", ") or "the file"
