"""The only module that knows tectonic, which turns LaTeX into a PDF."""

import re
import subprocess
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from pypdf import PdfReader

# Long enough for the first run, which downloads the LaTeX packages.
TIMEOUT_SECONDS = 300

SPECIAL = {
    "\\": r"\textbackslash{}",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    **{char: f"\\{char}" for char in "&%$#_{}"},
}


class LatexError(Exception):
    """The PDF couldn't be made."""


def escape(text: str) -> str:
    """Text as LaTeX that prints exactly that text."""
    # LaTeX prints every straight double quote as a closing one, so pair them up first.
    text = re.sub(r'"([^"]*)"', r"“\1”", text)
    return "".join(SPECIAL.get(char, char) for char in text)


def compile_pdf(tex: str) -> bytes:
    with TemporaryDirectory() as folder:
        source = Path(folder, "resume.tex")
        source.write_text(tex, encoding="utf-8")
        # Part of the text comes from a model that read a web page, so turn off LaTeX's shell access.
        command = ["tectonic", "--untrusted", "--chatter", "minimal", "--outdir", folder, str(source)]
        try:
            result = subprocess.run(command, capture_output=True, text=True, timeout=TIMEOUT_SECONDS)
        except FileNotFoundError:
            raise LatexError("tectonic isn't installed. Install it with: brew install tectonic") from None
        except subprocess.TimeoutExpired:
            raise LatexError(f"tectonic didn't finish within {TIMEOUT_SECONDS} seconds.") from None
        if result.returncode != 0:
            output = (result.stdout + result.stderr).strip().splitlines()
            raise LatexError("tectonic couldn't make the PDF:\n" + "\n".join(output[-15:]))
        return source.with_suffix(".pdf").read_bytes()


def page_count(pdf: bytes) -> int:
    return len(PdfReader(BytesIO(pdf)).pages)
