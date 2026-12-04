"""Tests for presubmit.py (the text checks and the page count; no PDF needed)."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import presubmit as ps  # noqa: E402

READY = r"""\documentclass{IEEEtran}
\begin{document}
\section{Introduction} Text, 50\% of it.
\section*{Contributions} A did X. B did Y.
\section*{AI Disclosure} We used Claude for code. We wrote the text ourselves.
\begin{thebibliography}{1}\end{thebibliography}
\end{document}
"""


def test_ready_report_passes():
    assert ps.tex_problems(READY) == []


def test_current_draft_fails_on_every_marker():
    tex = (Path(__file__).parent / "final_report.tex").read_text()
    text = " ".join(ps.tex_problems(tex))
    if "draftwatermark" not in tex:          # the team has started removing the markers: nothing to pin
        return
    for want in ("watermark", "DO NOT SUBMIT"):
        assert want in text


def test_contributions_marker():
    assert ps.tex_problems(READY.replace("B did Y.", "B drafted the final paper.")) == []
    assert "still marked" in " ".join(ps.tex_problems(READY.replace("B did Y.", "B did Y. (DRAFT)")))


def test_commented_watermark_is_fine_but_comment_marker_is_not():
    tex = READY.replace(r"\begin{document}", "% \\usepackage{draftwatermark}\n\\begin{document}")
    assert ps.tex_problems(tex) == []
    assert "DO NOT SUBMIT" in ps.tex_problems("% AI DRAFT. DO NOT SUBMIT AS IS.\n" + READY)[0]


def test_missing_sections_and_placeholders():
    tex = READY.replace(r"\section*{Contributions} A did X. B did Y.", r"TODO results")
    out = " ".join(ps.tex_problems(tex))
    assert "no Contributions section" in out and "TODO" in out


def test_body_pages():
    pages = ["intro", "methods", "results", "more", "discussion", "conclusion\n  REFERENCES\n[1] A."]
    assert ps.body_pages(pages) == 6
    assert ps.body_pages(pages[:5] + ["R EFERENCES\n[1] A."]) == 5      # heading starts the page
    assert ps.body_pages(["no heading"]) is None


def test_abstract_length():
    short = READY.replace(r"\begin{document}", r"\begin{document}\begin{abstract}" + "word " * 200 + r"\end{abstract}")
    assert ps.tex_problems(short) == []
    assert "abstract is 201 words" in " ".join(ps.tex_problems(short.replace("word \\end", "word word \\end")))
    tex = (Path(__file__).parent / "final_report.tex").read_text()
    assert ps.abstract_words(tex) <= ps.MAX_ABSTRACT_WORDS
