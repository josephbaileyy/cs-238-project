"""Fail if final_report.tex contains a number that isn't in FACTS.md.

    python3 docs/final_report/check_facts.py

Numbers are compared as written (commas and leading zeros stripped). Small integers used
as structure (section numbers, 1-10) and the years and arXiv IDs listed in FACTS.md are allowed.
"""
import re
import sys
from pathlib import Path

HERE = Path(__file__).parent
NUM = re.compile(r"(?<![\w.])\d[\d,]*(?:\.\d+)?")


def numbers(text: str) -> set[str]:
    out = set()
    for m in NUM.findall(text):
        n = m.replace(",", "").rstrip(".")
        if "." in n:
            n = n.lstrip("0") or "0"
        out.add(n)
    return out


def main() -> int:
    tex = (HERE / "final_report.tex").read_text()
    # Ignore LaTeX comments and the preamble (layout lengths such as 0.6in).
    body = tex.split(r"\begin{document}", 1)[-1]
    body = "\n".join(re.sub(r"(?<!\\)%.*", "", line) for line in body.splitlines())
    body = re.sub(r"\\(cite|ref|label|includegraphics)\{[^}]*\}", "", body)
    facts = numbers((HERE / "FACTS.md").read_text())
    allowed = {str(i) for i in range(11)}
    missing = sorted(numbers(body) - facts - allowed, key=lambda s: float(s))
    if missing:
        print("Numbers in final_report.tex that are not in FACTS.md:", ", ".join(missing))
        return 1
    print("check_facts: every number in final_report.tex is in FACTS.md")
    return 0


if __name__ == "__main__":
    sys.exit(main())
