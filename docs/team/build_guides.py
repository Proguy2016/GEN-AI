"""Build the team study guides (Markdown) into PDFs.

Usage:  python3.13 docs/team/build_guides.py            # every guide
        python3.13 docs/team/build_guides.py member1   # just one

Inside a guide, a line of the form

    @@code app/security.py 1-40@@

is replaced by those lines of the real file, with their real line numbers,
so the code printed in the guide always matches the repository.
"""

import html
import re
import sys
from pathlib import Path

import markdown
from playwright.sync_api import sync_playwright
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import get_lexer_for_filename, TextLexer

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CODE_RE = re.compile(r"^@@code (\S+)(?: (\d+)-(\d+))?@@\s*$", re.M)


def code_block(match: re.Match) -> str:
    path = ROOT / match.group(1)
    lines = path.read_text(encoding="utf-8").splitlines()
    start = int(match.group(2) or 1)
    end = int(match.group(3) or len(lines))
    chunk = "\n".join(lines[start - 1:end])
    try:
        lexer = get_lexer_for_filename(path.name)
    except Exception:
        lexer = TextLexer()
    formatter = HtmlFormatter(linenos="inline", linenostart=start, nowrap=False, cssclass="code")
    title = f"{match.group(1)}" + (f"  (lines {start}-{end})" if match.group(2) else "")
    return (f'\n\n<div class="listing"><div class="listing-title">{html.escape(title)}</div>'
            f"{highlight(chunk, lexer, formatter)}</div>\n\n")


CSS = HtmlFormatter(style="friendly").get_style_defs(".code") + """
@page { size: A4; }
body { font-family: "Segoe UI", Arial, sans-serif; font-size: 10.5pt; line-height: 1.5; color: #1b2430; }
h1 { font-size: 22pt; color: #14325c; margin: 0 0 4px; }
h2 { font-size: 15pt; color: #14325c; border-bottom: 2px solid #d8dfe8; padding-bottom: 3px;
     margin-top: 26px; break-before: page; break-after: avoid; }
h2.first { break-before: auto; }
h3 { font-size: 12pt; color: #14325c; margin-top: 18px; break-after: avoid; }
h4 { font-size: 10.5pt; color: #14325c; margin: 14px 0 4px; break-after: avoid; }
h5 { font-size: 10pt; color: #14325c; margin: 12px 0 4px; break-after: avoid; }
table { border-collapse: collapse; width: 100%; margin: 8px 0; font-size: 9.5pt; }
tr { break-inside: avoid; }
th, td { border: 1px solid #c9d2de; padding: 4px 6px; text-align: left; vertical-align: top; }
th { background: #eef2f7; }
td:first-child { white-space: nowrap; }
code { font-family: Consolas, monospace; font-size: 9pt; background: #f2f4f7; padding: 0 2px; }
pre { background: #f5f7fa; padding: 8px; font-size: 8.5pt; white-space: pre-wrap; }
.listing { margin: 10px 0 16px; border: 1px solid #d8dfe8; }
.listing-title { background: #14325c; color: #fff; font: 600 9pt Consolas, monospace; padding: 4px 8px; }
.listing pre { margin: 0; background: #fbfcfd; font-size: 8pt; line-height: 1.35; }
.code .linenos { color: #8a96a8; padding-right: 8px; user-select: none; }
blockquote { margin: 8px 0; padding: 6px 12px; background: #fff7e6; border-left: 4px solid #e8a33a; }
.eli5 { background: #eef5ff; border-left: 4px solid #14325c; padding: 6px 12px; margin: 8px 0; }
"""


def build(src: Path) -> Path:
    text = src.read_text(encoding="utf-8")
    text = CODE_RE.sub(code_block, text)
    body = markdown.markdown(text, extensions=["tables", "fenced_code", "md_in_html"])
    body = body.replace("<h2>", '<h2 class="first">', 1)
    title = src.stem
    doc = f"<!DOCTYPE html><html><head><meta charset='utf-8'><style>{CSS}</style></head><body>{body}</body></html>"
    dst = src.with_suffix(".pdf")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.set_content(doc, wait_until="load")
        page.pdf(path=str(dst), format="A4", print_background=True, display_header_footer=True,
                 header_template="<span></span>",
                 footer_template='<div style="font-size:8px;width:100%;text-align:center;color:#666">'
                                 f'Interlock team guide: {html.escape(title)}, page <span class="pageNumber"></span>'
                                 ' of <span class="totalPages"></span></div>',
                 margin={"top": "16mm", "bottom": "16mm", "left": "14mm", "right": "14mm"})
        browser.close()
    return dst


if __name__ == "__main__":
    wanted = sys.argv[1:]
    guides = sorted(HERE.glob("member*.md")) + sorted(HERE.glob("sandbox*.md"))
    for src in guides:  # the guides; README.md stays Markdown
        if not wanted or any(w in src.stem for w in wanted):
            print("built", build(src))
