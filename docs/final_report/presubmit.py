"""Run before submitting the final report; it fails until the report is ready to hand in.

    python3 docs/final_report/presubmit.py

Checks the course requirements and our own rules (README, docs/CONCLUSIONS.md):
- the AI-draft watermark and the "do not submit" marker are gone (rewrite in your own words first);
- the PDF is built from the current .tex, and its body (before References) is 4 to 6 pages;
- a Contributions section and an AI Disclosure section exist, and neither still reads as the AI draft;
- no TODO / TBD / XXX is left in the text;
- every number is in FACTS.md (check_facts.py).
Needs pdftotext and pdfinfo (poppler).
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
TEX, PDF = HERE / "final_report.tex", HERE / "final_report.pdf"
MIN_BODY, MAX_BODY = 4, 6
MAX_ABSTRACT_WORDS = 200  # IEEE asks for 150 to 250; a skimmer reads the abstract whole
REFS = re.compile(r"R\s*E\s*F\s*E\s*R\s*E\s*N\s*C\s*E\s*S", re.I)


def uncommented(tex: str) -> str:
    return "\n".join(re.sub(r"(?<!\\)%.*", "", line) for line in tex.splitlines())


def section(tex: str, name: str) -> str | None:
    """Text of the first \\section or \\section* whose title starts with name, up to the next section."""
    m = re.search(r"\\section\*?\{(" + re.escape(name) + r"[^}]*)\}(.*?)(?=\\section|\\begin\{thebibliography\}|\\end\{document\}|$)",
                  tex, re.S | re.I)
    return None if not m else m.group(1) + "\n" + m.group(2)


def abstract_words(tex: str) -> int | None:
    m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", uncommented(tex), re.S)
    return None if not m else len(re.sub(r"\\[a-zA-Z]+\*?", " ", m.group(1)).split())


def tex_problems(tex: str) -> list[str]:
    body, out = uncommented(tex), []
    n = abstract_words(tex)
    if n is not None and n > MAX_ABSTRACT_WORDS:
        out.append(f"the abstract is {n} words; keep it to {MAX_ABSTRACT_WORDS}")
    if re.search(r"draftwatermark|\\SetWatermark", body):
        out.append("the AI-draft watermark is still on: delete the two draftwatermark lines once the text is yours")
    if "DO NOT SUBMIT" in tex:
        out.append('the "AI-DRAFTED REFERENCE ... DO NOT SUBMIT AS IS" comment is still in the .tex: '
                   "delete it once the text is rewritten in your own words")
    contrib = section(body, "Contributions")
    if contrib is None:
        out.append("no Contributions section (the course requires one)")
    elif re.search(r"\bDRAFT\b", contrib) or re.search(r"to confirm", contrib, re.I):  # "drafted the paper" is fine
        out.append("the Contributions section is still marked as a draft: confirm it with the team")
    ai = section(body, "AI Disclosure")
    if ai is None:
        out.append("no AI Disclosure section (the course requires one)")
    elif re.search(r"text of this report|report's text|drafted with Claude", ai, re.I):
        out.append("the AI Disclosure still describes the AI-drafted text: update it to how you actually wrote the report")
    doc = body.split(r"\begin{document}", 1)[-1]
    left = sorted(set(re.findall(r"\b(TODO|TBD|XXX|FIXME)\b", doc)))
    if left:
        out.append(f"placeholders left in the text: {', '.join(left)}")
    return out


def body_pages(page_texts: list[str]) -> int | None:
    """Pages before the references: the page with the References heading counts unless the heading starts it."""
    for i, text in enumerate(page_texts):
        m = REFS.search(text)
        if m:
            return i if not text[:m.start()].strip() else i + 1
    return None


def pdf_pages() -> list[str]:
    n = int(re.search(r"Pages:\s+(\d+)", subprocess.run(["pdfinfo", str(PDF)], capture_output=True, text=True,
                                                         check=True).stdout).group(1))
    return [subprocess.run(["pdftotext", "-layout", "-f", str(p), "-l", str(p), str(PDF), "-"],
                           capture_output=True, text=True, check=True).stdout for p in range(1, n + 1)]


def pdf_problems() -> list[str]:
    if not PDF.exists():
        return ["final_report.pdf is missing: build it from final_report.tex"]
    out = []
    if PDF.stat().st_mtime < TEX.stat().st_mtime:
        out.append("final_report.pdf is older than final_report.tex (or both just came from git): rebuild it")
    pages = pdf_pages()   # the watermark isn't extractable text, so it's checked in the .tex and by the rebuild check
    n = body_pages(pages)
    if n is None:
        out.append("couldn't find the References heading in the PDF")
    elif not MIN_BODY <= n <= MAX_BODY:
        out.append(f"the body is {n} pages; the course asks for {MIN_BODY} to {MAX_BODY}, excluding references")
    return out


def main() -> int:
    sys.path.insert(0, str(HERE))
    import check_facts  # noqa: PLC0415
    problems = tex_problems(TEX.read_text()) + pdf_problems()
    if check_facts.main() != 0:
        problems.append("check_facts failed (above): add each number to FACTS.md with its source, or fix it")
    for p in problems:
        print("FAIL:", p)
    if problems:
        print(f"presubmit: {len(problems)} problem(s); not ready to submit")
        return 1
    print("presubmit: ready to submit (still read the PDF yourselves)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
