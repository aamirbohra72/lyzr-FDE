"""Render the one-page memo and write-ups to PDF for submission."""

from __future__ import annotations

from pathlib import Path

from fpdf import FPDF

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
OUT = ROOT / "docs" / "pdf"


class MemoPDF(FPDF):
    def footer(self) -> None:
        self.set_y(-12)
        self.set_font("Helvetica", "I", 8)
        self.set_text_color(90, 90, 90)
        self.cell(0, 8, f"Lyzr FDE take-home  |  Track A  |  {self.page_no()}", align="C")


def _ascii(text: str) -> str:
    repl = {
        "\u2014": "-",
        "\u2013": "-",
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2265": ">=",
        "\u2264": "<=",
        "\u2192": "->",
        "\u00d7": "x",
        "\u2248": "~",
        "\u2022": "-",
        "\u00b7": "-",
        "\u2260": "!=",
    }
    for a, b in repl.items():
        text = text.replace(a, b)
    return text.encode("latin-1", "replace").decode("latin-1")


def _write_markdownish(pdf: MemoPDF, text: str, *, body_size: int = 9) -> None:
    usable = pdf.w - pdf.l_margin - pdf.r_margin
    for raw in text.splitlines():
        line = _ascii(raw.rstrip())
        pdf.set_x(pdf.l_margin)
        if not line:
            pdf.ln(2)
            continue
        try:
            if line.startswith("# "):
                pdf.set_font("Helvetica", "B", 13)
                pdf.multi_cell(usable, 7, line[2:])
                pdf.ln(1)
                continue
            if line.startswith("## "):
                pdf.ln(1)
                pdf.set_font("Helvetica", "B", 10)
                pdf.multi_cell(usable, 6, line[3:])
                continue
            if line.startswith("|"):
                pdf.set_font("Helvetica", "I", max(7, body_size - 1))
                parts = [part.strip() for part in line.strip("|").split("|")]
                stripped = " / ".join(p for p in parts if p)
                if stripped and not all(ch in "-: " for ch in stripped.replace("/", "")):
                    pdf.multi_cell(usable, 4.0, "- " + stripped[:450])
                continue
            pdf.set_font("Helvetica", "", body_size)
            clean = line.replace("**", "").replace("`", "").replace("*", "")
            pdf.multi_cell(usable, 4.4, clean)
        except Exception as exc:
            raise RuntimeError(f"PDF failed on line: {line!r}") from exc


def render(src: Path, dest: Path, *, body_size: int = 9) -> None:
    pdf = MemoPDF(format="Letter")
    pdf.set_auto_page_break(auto=True, margin=16)
    pdf.add_page()
    pdf.set_margins(16, 14, 16)
    _write_markdownish(pdf, src.read_text(encoding="utf-8"), body_size=body_size)
    dest.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(dest))
    print(f"Wrote {dest} ({pdf.page_no()} page(s))")


def main() -> None:
    render(DOCS / "PART1_SCOPING_NOTE.md", OUT / "PART1_SCOPING_NOTE.pdf", body_size=8)
    render(DOCS / "OPTIMIZATION_WRITEUP.md", OUT / "OPTIMIZATION_WRITEUP.pdf", body_size=8)
    render(DOCS / "MOVING_TARGET.md", OUT / "MOVING_TARGET.pdf", body_size=9)


if __name__ == "__main__":
    main()
