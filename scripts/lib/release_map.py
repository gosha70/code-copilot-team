#!/usr/bin/env python3
"""Render a release map page from its sources, and check pages against them (#576).

A page is made from four files and nothing else (FR-2):

  scripts/release-map/template.html       layout, CSS and script
  scripts/release-map/notes/<version>.md  the hand-written narrative
  CHANGELOG.md, its ## [<version>] section summary, counts, highlights, upgrade steps
  shared/features/catalog.yaml            the tool-support matrix

Every reader raises ReleaseMapError, which names the file and the rule it broke;
the caller prints it and exits 1. The HTML is written here, complete: the
template's script only shows what is already in the page, so source text never
lands in a script string and escaping is HTML escaping and nothing else (FR-7).

Usage (called by scripts/generate-release-map.sh):
  release_map.py render <version> --template T --notes-dir N --changelog C --catalog K --package P
  release_map.py check --out-dir O --template T --notes-dir N --changelog C --catalog K --package P
"""
from __future__ import annotations

import argparse
import difflib
import html
import json
import posixpath
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import cct_features  # noqa: E402

VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
PAGE_NAME = "cct-{version}-release-map.html"
COMMAND = "scripts/generate-release-map.sh"

# FR-6: the notes' sections, in tab order. The tab id is fixed here, so a
# fragment link to a tab survives a release.
TAB_STATUS = "status"
TAB_NEW = "whats-new"
TAB_PARTS = "parts"
TAB_FIRST = "first-session"
TAB_UPGRADE = "upgrade"
TAB_COMMANDS = "commands"
TAB_TOOLS = "tools"
TAB_NEXT = "next"
SECTIONS = [
    ("Release status", TAB_STATUS),
    ("What's new", TAB_NEW),
    ("Who does what", TAB_PARTS),
    ("First session", TAB_FIRST),
    ("Upgrade", TAB_UPGRADE),
    ("Commands", TAB_COMMANDS),
    ("Tool support", TAB_TOOLS),
    ("What comes next", TAB_NEXT),
]
SECTION_TAB = dict(SECTIONS)

FM_VERSION = "version"
FM_PREVIOUS = "previous"
FM_RELEASED = "released"
FM_FROZEN = "frozen"
FM_KEYS = (FM_VERSION, FM_PREVIOUS, FM_RELEASED, FM_FROZEN)
FROZEN_VALUES = {"true": True, "false": False}

HIGHLIGHTS = "highlights"
UPGRADE_SUFFIX = "upgrade notes"
# Markdown bullet markers other than "- ": refused, not counted as text.
OTHER_BULLETS = ("* ", "+ ")

SUPPORT = ("enforced", "advisory", "neutral", "unsupported")
SYM = {"enforced": "●", "advisory": "◐", "neutral": "○", "unsupported": "–"}
LEGEND = {
    "enforced": "enforced",
    "advisory": "advisory",
    "neutral": "works with any tool",
    "unsupported": "not delivered",
}
FEATURE_FIELDS = ("id", "title", "problem", "maturity", "since", "adapters")
UNRELEASED = "unreleased"

PLACEHOLDER_RE = re.compile(r"\{\{([a-z_]+)\}\}")
LINK_SCHEMES = ("http", "https", "mailto")
SCHEME_RE = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
# One pass over a line of text. Code comes first in the alternation and is
# never looked into, so `#12` inside backticks stays text (plan, Risks).
INLINE_RE = re.compile(
    r"`(?P<code>[^`\n]+)`"
    r"|\[(?P<ltext>[^\]\n]+)\]\((?P<target>[^)\s]+)\)"
    r"|\*\*(?P<bold>.+?)\*\*"
    r"|(?<![\w&#/])#(?P<issue>\d+)\b"
)
ISSUE_RE = re.compile(r"(?<![\w&#/])#(\d+)\b")
CODE_RE = re.compile(r"`[^`\n]+`")
BOLD_LEAD_RE = re.compile(r"^\*\*(.+?)\*\*")
FENCE = "```"
TABLE_SEP_RE = re.compile(r"^\|?\s*:?-{3,}:?\s*(\|\s*:?-{3,}:?\s*)*\|?$")
DIFF_LINES = 40


class ReleaseMapError(Exception):
    """A source that cannot make a page: the file, the line if one, the rule."""

    def __init__(self, path: Path | str, rule: str, line: int | None = None):
        self.path, self.rule, self.line = shown(Path(path)), rule, line
        where = f"{self.path}:{line}" if line else self.path
        super().__init__(f"{where}: {rule}")


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def read_text(path: Path, what: str) -> str:
    if not path.is_file():
        raise ReleaseMapError(path, f"{what} not found")
    try:
        return path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise ReleaseMapError(path, f"{what} cannot be read: {exc}") from exc


# ── the Markdown subset (FR-7) ───────────────────────────────────────────


class Context:
    """What a link needs: the repository's address and the tag pages link at."""

    def __init__(self, repo_url: str, version: str):
        self.repo = repo_url
        self.tag = f"v{version}"

    def issue(self, number: str) -> str:
        return f'<a href="{esc(self.repo)}/issues/{number}" target="_blank" rel="noopener">#{number}</a>'

    def href(self, target: str) -> str | None:
        """A target's address, or None when it is shown as written."""
        if SCHEME_RE.match(target):
            scheme = target.split(":", 1)[0].lower()
            return target if scheme in LINK_SCHEMES else None
        path = target
        while path.startswith("./"):
            path = path[2:]
        path = path.lstrip("/")
        anchor = ""
        if "#" in path:
            path, anchor = path.split("#", 1)
            anchor = "#" + anchor
        norm = posixpath.normpath(path) if path else ""
        if not norm or norm == "." or norm.startswith(".."):
            return None
        return f"{self.repo}/blob/{self.tag}/{norm}{anchor}"

    def link(self, label_html: str, target: str) -> str | None:
        href = self.href(target)
        if href is None:
            return None
        return f'<a href="{esc(href)}" target="_blank" rel="noopener">{label_html}</a>'


def inline(text: str, ctx: Context, links: bool = True) -> str:
    """One line of text as HTML. With links=False (inside a button), a link
    shows its text and an issue number stays text."""
    out: list[str] = []
    pos = 0
    for m in INLINE_RE.finditer(text):
        out.append(esc(text[pos:m.start()]))
        pos = m.end()
        if m.group("code") is not None:
            out.append(f"<code>{esc(m.group('code'))}</code>")
        elif m.group("ltext") is not None:
            label = inline(m.group("ltext"), ctx, links=False)
            made = ctx.link(label, m.group("target")) if links else label
            # A refused target is shown as written; its label is still text we read.
            out.append(made if made is not None else f"[{label}]({esc(m.group('target'))})")
        elif m.group("bold") is not None:
            out.append(f"<b>{inline(m.group('bold'), ctx, links)}</b>")
        else:
            out.append(ctx.issue(m.group("issue")) if links else esc(m.group(0)))
    out.append(esc(text[pos:]))
    return "".join(out)


def issues_in(text: str) -> list[str]:
    """The issue numbers a text names outside code, each once, in order."""
    seen: list[str] = []
    for n in ISSUE_RE.findall(CODE_RE.sub("", text)):
        if n not in seen:
            seen.append(n)
    return seen


def code_block(body: str) -> str:
    return f'<div class="cmd"><pre><code>{esc(body)}</code></pre><button class="copy" type="button">Copy</button></div>'


def table_cells(row: str) -> list[str]:
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|"):
        row = row[:-1]
    return [c.strip() for c in row.split("|")]


def blocks(lines: list[tuple[int, str]], path: Path) -> list[tuple]:
    """Split numbered lines into blocks: ("p", text), ("ul", [items]),
    ("code", text), ("table", header, rows). Heading lines are removed
    first, by split_headings; a heading line given here is paragraph text."""
    out: list[tuple] = []
    i = 0
    while i < len(lines):
        num, line = lines[i]
        if not line.strip():
            i += 1
            continue
        if line.startswith(FENCE):
            body: list[str] = []
            i += 1
            while i < len(lines) and not lines[i][1].startswith(FENCE):
                body.append(lines[i][1])
                i += 1
            if i == len(lines):
                raise ReleaseMapError(path, "a fenced block is not closed", num)
            out.append(("code", "\n".join(body)))
            i += 1
            continue
        # The reader does not guess at a shape it does not know.
        if line.startswith(OTHER_BULLETS):
            raise ReleaseMapError(path, f"a bullet starts with {line[:2].strip()}; the reader knows only - bullets", num)
        if line.startswith("|"):
            if not (i + 1 < len(lines) and TABLE_SEP_RE.match(lines[i + 1][1].strip())):
                raise ReleaseMapError(path, "a table needs a |---| separator row after its header", num)
            header = table_cells(line)
            rows: list[list[str]] = []
            i += 2
            while i < len(lines) and lines[i][1].startswith("|"):
                cells = table_cells(lines[i][1])
                if len(cells) != len(header):
                    raise ReleaseMapError(
                        path, f"a table row has {len(cells)} cells and its header {len(header)}", lines[i][0])
                rows.append(cells)
                i += 1
            if not rows:
                raise ReleaseMapError(path, "a table has no rows under its separator", num)
            out.append(("table", header, rows))
            continue
        if line.startswith("- "):
            items: list[str] = []
            while i < len(lines) and lines[i][1].startswith("- "):
                parts = [lines[i][1][2:].strip()]
                i += 1
                while i < len(lines) and lines[i][1].startswith(" ") and lines[i][1].strip():
                    parts.append(lines[i][1].strip())
                    i += 1
                items.append(" ".join(parts))
            out.append(("ul", items))
            continue
        para: list[str] = []
        while i < len(lines):
            text = lines[i][1]
            if not text.strip() or text.startswith((FENCE, "- ", "|", *OTHER_BULLETS)):
                break
            para.append(text.strip())
            i += 1
        out.append(("p", " ".join(para)))
    return out


def render_blocks(parts: list[tuple], ctx: Context) -> str:
    html_parts: list[str] = []
    for b in parts:
        if b[0] == "p":
            html_parts.append(f"<p>{inline(b[1], ctx)}</p>")
        elif b[0] == "ul":
            html_parts.append("<ul>" + "".join(f"<li>{inline(x, ctx)}</li>" for x in b[1]) + "</ul>")
        elif b[0] == "code":
            html_parts.append(code_block(b[1]))
        else:
            head = "".join(f"<th>{inline(c, ctx)}</th>" for c in b[1])
            body = "".join("<tr>" + "".join(f"<td>{inline(c, ctx)}</td>" for c in r) + "</tr>" for r in b[2])
            html_parts.append(f'<div class="scroll"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>')
    return "\n".join(html_parts)


def prose(parts: list[tuple], ctx: Context) -> str:
    return f'<div class="prose">\n{render_blocks(parts, ctx)}\n</div>' if parts else ""


def split_headings(lines: list[tuple[int, str]], marker: str, path: Path) -> tuple[list, list]:
    """Lines before the first `marker` heading, and [(name, line no, lines)]
    for each heading. A heading inside a fenced block is text, so lines that
    end inside a block are an error: the headings after its fence were read as text."""
    before: list[tuple[int, str]] = []
    groups: list[tuple[str, int, list]] = []
    opened: int | None = None
    for num, line in lines:
        if line.startswith(FENCE):
            opened = num if opened is None else None
        if opened is None and line.startswith(marker):
            groups.append((line[len(marker):].strip(), num, []))
            continue
        (groups[-1][2] if groups else before).append((num, line))
    if opened is not None:
        raise ReleaseMapError(path, "a fenced block is not closed", opened)
    return before, groups


# ── the notes (FR-6) ─────────────────────────────────────────────────────


def read_notes(path: Path) -> dict:
    """{"meta": {...}, "frozen": bool, "sections": {name: {"intro": blocks,
    "boxes": [{"title", "line", "rest"}]}}}"""
    if not VERSION_RE.match(path.stem):
        raise ReleaseMapError(path, f"a notes file is named <version>.md, as 2.3.0.md; {path.name} is not")
    text = read_text(path, "the notes file")
    raw = text.split("\n")
    if not raw or raw[0].strip() != "---":
        raise ReleaseMapError(path, "the notes file starts with a --- frontmatter", 1)
    meta: dict[str, str] = {}
    end = None
    for i in range(1, len(raw)):
        line = raw[i]
        if line.strip() == "---":
            end = i
            break
        if not line.strip():
            continue
        key, sep, value = line.partition(":")
        key = key.strip()
        if not sep or key not in FM_KEYS:
            raise ReleaseMapError(path, f"frontmatter lines are key: value with a key from {', '.join(FM_KEYS)}", i + 1)
        if key in meta:
            raise ReleaseMapError(path, f"frontmatter key {key} is given twice", i + 1)
        meta[key] = value.strip()
    if end is None:
        raise ReleaseMapError(path, "the frontmatter is not closed with ---", 1)
    # Every key must be present. Only `released` may be empty: empty means the
    # release is in preparation (FR-6); version, previous and frozen are checked below.
    missing = [k for k in FM_KEYS if k not in meta]
    if missing:
        raise ReleaseMapError(path, f"the frontmatter has no {', '.join(missing)}")
    if meta[FM_VERSION] != path.stem:
        raise ReleaseMapError(path, f"version is {meta[FM_VERSION] or '(empty)'}, and must equal the file's name, {path.stem}")
    if not meta[FM_PREVIOUS]:
        raise ReleaseMapError(path, "previous is empty: name the release this one upgrades from")
    if meta[FM_FROZEN] not in FROZEN_VALUES:
        raise ReleaseMapError(path, "frozen is true or false")

    body = [(i + 1, raw[i]) for i in range(end + 1, len(raw))]
    before, groups = split_headings(body, "## ", path)
    for num, line in before:
        if line.strip():
            raise ReleaseMapError(path, "text before the first ## section", num)
    sections: dict[str, dict] = {}
    for name, num, lines in groups:
        if name not in SECTION_TAB:
            allowed = ", ".join(n for n, _ in SECTIONS)
            raise ReleaseMapError(path, f"## {name} is not a section; the sections are {allowed}", num)
        if name in sections:
            raise ReleaseMapError(path, f"## {name} is given twice", num)
        intro, box_groups = split_headings(lines, "### ", path)
        boxes = []
        for title, bnum, blines in box_groups:
            if not title:
                raise ReleaseMapError(path, "a ### heading has no title", bnum)
            boxes.append({"title": title, "line": bnum, "blocks": blocks(blines, path)})
        sections[name] = {"intro": blocks(intro, path), "boxes": boxes}
    return {"meta": meta, "frozen": FROZEN_VALUES[meta[FM_FROZEN]], "sections": sections}


# ── the CHANGELOG section (FR-3, FR-4) ───────────────────────────────────


def bullets(path: Path, group: str, lines: list[tuple[int, str]]) -> tuple[list, list]:
    """A group's introduction (lines before its first bullet) and its bullets,
    each [(line no, text)]. A line after the first bullet that belongs to no
    bullet is an error: the reader does not guess at a shape it does not know."""
    intro: list[tuple[int, str]] = []
    items: list[tuple[int, str]] = []
    parts: list[str] | None = None
    start = 0
    for num, line in lines:
        if line.startswith("- "):
            if parts is not None:
                items.append((start, " ".join(parts)))
            parts, start = [line[2:].strip()], num
        elif parts is None:
            intro.append((num, line))
        elif line.startswith(" ") and line.strip():
            parts.append(line.strip())
        elif line.strip():
            raise ReleaseMapError(path, f"a line under ### {group} belongs to no bullet", num)
    if parts is not None:
        items.append((start, " ".join(parts)))
    return intro, items


def bold_lead(path: Path, group: str, num: int, text: str) -> tuple[str, str]:
    m = BOLD_LEAD_RE.match(text)
    if not m:
        raise ReleaseMapError(path, f"a bullet under ### {group} has no bold lead (**...**)", num)
    return m.group(1).rstrip(" .:,;"), text[m.end():].strip()


def read_changelog(path: Path, version: str) -> dict:
    text = read_text(path, "the CHANGELOG")
    raw = text.split("\n")
    head = re.compile(r"^## \[" + re.escape(version) + r"\](\s.*)?$")
    start = next((i for i, line in enumerate(raw) if head.match(line)), None)
    if start is None:
        raise ReleaseMapError(path, f"there is no ## [{version}] section")
    lines: list[tuple[int, str]] = []
    for i in range(start + 1, len(raw)):
        if raw[i].startswith("## "):
            break
        lines.append((i + 1, raw[i]))
    if not any(line.strip() for _, line in lines):
        raise ReleaseMapError(path, f"the ## [{version}] section is empty", start + 1)
    summary, groups = split_headings(lines, "### ", path)
    parts = [(f"in the ## [{version}] summary", summary)] + [(f"under ### {n}", g) for n, _, g in groups]
    for where, glines in parts:
        fenced = False
        for lnum, line in glines:
            if line.startswith(FENCE):
                fenced = not fenced
            elif not fenced and line.startswith(OTHER_BULLETS):
                raise ReleaseMapError(path, f"a bullet {where} starts with {line[:2].strip()}; "
                                      "the reader knows only - bullets", lnum)
    out = {"summary": summary, "counts": [], "highlights": None, "upgrade": None}
    for name, num, glines in groups:
        key = name.lower()
        if key == HIGHLIGHTS:
            if out["highlights"] is not None:
                raise ReleaseMapError(path, f"### {name} is given twice", num)
            _, items = bullets(path, name, glines)
            out["highlights"] = [(*bold_lead(path, name, n, t), t) for n, t in items]
        elif key.endswith(UPGRADE_SUFFIX):
            if out["upgrade"] is not None:
                raise ReleaseMapError(path, f"### {name} is given twice: the section already has upgrade notes", num)
            intro, items = bullets(path, name, glines)
            out["upgrade"] = {"intro": intro, "steps": [bold_lead(path, name, n, t) for n, t in items]}
        else:
            count, fenced = 0, False
            for _, line in glines:
                if line.startswith(FENCE):
                    fenced = not fenced
                elif not fenced and line.startswith("- "):
                    count += 1
            out["counts"].append((name, count))
    return out


# ── the catalog (FR-5) ───────────────────────────────────────────────────


def read_catalog(path: Path) -> dict:
    if not path.is_file():
        raise ReleaseMapError(path, "the feature catalog not found")
    try:
        features = cct_features.parse_minimal_yaml(path)
    except SystemExit as exc:  # its reader reports on stderr and exits
        raise ReleaseMapError(path, "the feature catalog cannot be read (see the line above)") from exc
    tools: list[str] = []
    for f in features:
        missing = [k for k in FEATURE_FIELDS if not f.get(k)]
        if missing:
            raise ReleaseMapError(path, f"feature {f.get('id', '?')} has no {', '.join(missing)}")
        for tool in f["adapters"]:
            if tool not in tools:
                tools.append(tool)
    for f in features:
        for tool in tools:
            value = f["adapters"].get(tool)
            if value not in SUPPORT:
                raise ReleaseMapError(
                    path, f"feature {f['id']}: support on {tool} is {value or '(none)'}, not one of {', '.join(SUPPORT)}")
    return {"features": features, "tools": tools}


def read_repo_url(path: Path) -> str:
    try:
        url = json.loads(read_text(path, "package.json"))["repository"]["url"]
    except (json.JSONDecodeError, KeyError, TypeError) as exc:
        raise ReleaseMapError(path, "package.json has no repository.url") from exc
    url = re.sub(r"^git\+", "", url)
    url = re.sub(r"\.git$", "", url).rstrip("/")
    if not url.startswith("https://"):
        raise ReleaseMapError(path, f"repository.url is {url}, not an https address")
    return url


# ── the page ─────────────────────────────────────────────────────────────


class Page:
    """Collects one tab's boxes and their details while the tab is written."""

    def __init__(self, ctx: Context):
        self.ctx = ctx
        self.details: list[str] = []

    def detail(self, box_id: str, chip: str, title_html: str, body: str) -> None:
        self.details.append(
            f'<div class="detail" id="detail-{box_id}">'
            f'<div class="sec"><span class="chip">{esc(chip)}</span><h3>{title_html}</h3></div>\n{body}\n</div>')

    def note_boxes(self, tab: str, label: str, boxes: list[dict]) -> str:
        if not boxes:
            return ""
        out = []
        for n, box in enumerate(boxes, 1):
            box_id = f"{tab}-{n}"
            parts = box["blocks"]
            sub = parts[0][1] if parts and parts[0][0] == "p" else None
            title = box["title"]
            line = f'<span class="s">{inline(sub, self.ctx, links=False)}</span>' if sub else ""
            out.append(f'<button class="box" type="button" data-select="{box_id}" aria-pressed="false">'
                       f'<span class="t">{inline(title, self.ctx, links=False)}</span>{line}</button>')
            self.detail(box_id, label, inline(title, self.ctx), render_blocks(parts, self.ctx))
        return '<div class="grid-2">\n' + "\n".join(out) + "\n</div>"


def refs(numbers: list[str]) -> str:
    return '<span class="refs">' + "".join(f'<span class="tag">#{n}</span>' for n in numbers) + "</span>" if numbers else ""


def whats_new(page: Page, log: dict, version: str, changelog_path: Path) -> str:
    ctx = page.ctx
    out = []
    summary = blocks(log["summary"], changelog_path)
    if summary:
        out.append(prose(summary, ctx))
    if log["counts"]:
        out.append('<div class="counts">' + "".join(
            f'<span class="pill">{n} {esc(name)}</span>' for name, n in log["counts"]) + "</div>")
    if log["highlights"]:
        boxes = []
        for n, (title, _rest, whole) in enumerate(log["highlights"], 1):
            box_id = f"{TAB_NEW}-highlight-{n}"
            boxes.append(f'<button class="box highlight" type="button" data-select="{box_id}" aria-pressed="false">'
                         f'<span class="t">{inline(title, ctx, links=False)}</span>{refs(issues_in(whole))}</button>')
            page.detail(box_id, "Highlight", inline(title, ctx), f"<p>{inline(whole, ctx)}</p>")
        out.append(f'<div class="view-head"><h3>Highlights</h3><p class="foot">From the [{esc(version)}] section of the CHANGELOG.</p></div>')
        out.append('<div class="grid-2">\n' + "\n".join(boxes) + "\n</div>")
    return "\n".join(out)


def upgrade(page: Page, log: dict, changelog_path: Path) -> str:
    if not log["upgrade"]:
        return ""
    ctx = page.ctx
    out = []
    intro = blocks(log["upgrade"]["intro"], changelog_path)
    if intro:
        out.append(prose(intro, ctx))
    steps = []
    for n, (title, rest) in enumerate(log["upgrade"]["steps"], 1):
        text = f'<span class="s">{inline(rest, ctx)}</span>' if rest else ""
        steps.append(f'<div class="box step"><span class="n">{n}</span><span class="t">{inline(title, ctx)}</span>{text}</div>')
    if steps:
        out.append('<div class="steps">\n' + "\n".join(steps) + "\n</div>")
    return "\n".join(out)


def tool_support(page: Page, catalog: dict, version: str) -> str:
    ctx = page.ctx
    tools, features = catalog["tools"], catalog["features"]
    new = {f"v{version}", UNRELEASED}
    cells = []
    for tool in tools:
        enf = sum(1 for f in features if f["adapters"][tool] == "enforced")
        adv = sum(1 for f in features if f["adapters"][tool] == "advisory")
        cells.append(f'<div class="cell"><div class="k">{esc(tool)}</div>'
                     f'<div class="v"><b>{enf}</b> enforced · <b>{adv}</b> advisory</div></div>')
    legend = "".join(f'<span><span class="sym {k}">{SYM[k]}</span> {esc(v)}</span>' for k, v in LEGEND.items())
    head = "<th>Feature</th><th>Since</th>" + "".join(f"<th>{esc(t)}</th>" for t in tools)
    rows = []
    for n, f in enumerate(features, 1):
        box_id = f"{TAB_TOOLS}-feature-{n}"
        since = (f'<span class="tag new">{esc(f["since"])}</span>' if f["since"] in new
                 else f'<span class="mono">{esc(f["since"])}</span>')
        marks = "".join(f'<td><span class="sym {f["adapters"][t]}" title="{f["adapters"][t]}">{SYM[f["adapters"][t]]}</span></td>'
                        for t in tools)
        rows.append(f'<tr tabindex="0" data-select="{box_id}" aria-selected="false"><td>{esc(f["title"])} '
                    f'<span class="tag">{esc(f["maturity"])}</span></td><td>{since}</td>{marks}</tr>')
        per_tool = "".join(f'<li><code>{esc(t)}</code>: {esc(f["adapters"][t])}</li>' for t in tools)
        body = f'<p>{inline(f["problem"], ctx)}</p>\n<div class="sec"><div class="k">Per tool</div><ul>{per_tool}</ul></div>'
        guide = f.get("guide")
        if guide:
            made = ctx.link(esc(guide), guide)
            body += f'\n<p class="foot">Guide: {made if made else esc(guide)}</p>'
        page.detail(box_id, f'{f["maturity"]} · since {f["since"]}', esc(f["title"]), body)
    return "\n".join([
        '<div class="adapter-sum">\n' + "\n".join(cells) + "\n</div>",
        f'<div class="legend">{legend}</div>',
        f'<div class="scroll"><table class="matrix"><thead><tr>{head}</tr></thead><tbody>\n'
        + "\n".join(rows) + "\n</tbody></table></div>",
    ])


def fill(template: str, template_path: Path, values: dict[str, str]) -> str:
    names = set(PLACEHOLDER_RE.findall(template))
    unfilled = sorted(names - set(values))
    unused = sorted(set(values) - names)
    if unfilled:
        raise ReleaseMapError(template_path, f"placeholder {{{{{unfilled[0]}}}}} has no value")
    if unused:
        raise ReleaseMapError(template_path, f"the template has no {{{{{unused[0]}}}}} placeholder")
    # One pass: a value that happens to contain {{name}} is not filled again.
    return PLACEHOLDER_RE.sub(lambda m: values[m.group(1)], template)


def render(template_path: Path, notes: dict, changelog_path: Path, catalog_path: Path,
           repo_url: str) -> str:
    template = read_text(template_path, "the template")
    version = notes["meta"][FM_VERSION]
    log = read_changelog(changelog_path, version)
    catalog = read_catalog(catalog_path)
    ctx = Context(repo_url, version)
    previous = notes["meta"][FM_PREVIOUS]

    tabs: list[tuple[str, str, str]] = []
    for name, tab in SECTIONS:
        section = notes["sections"].get(name, {"intro": [], "boxes": []})
        label = f"Upgrade from {previous}" if tab == TAB_UPGRADE else name
        page = Page(ctx)
        derived = ""
        if tab == TAB_NEW:
            derived = whats_new(page, log, version, changelog_path)
        elif tab == TAB_UPGRADE:
            derived = upgrade(page, log, changelog_path)
        elif tab == TAB_TOOLS:
            derived = tool_support(page, catalog, version)
        parts = [prose(section["intro"], ctx), derived, page.note_boxes(tab, name, section["boxes"])]
        parts = [p for p in parts if p]
        if not parts:
            continue  # FR-6: a tab with nothing to show is left out
        details = ('\n<div class="details" hidden>\n' + "\n".join(page.details) + "\n</div>") if page.details else ""
        body = f'<div class="view-head"><h2>{esc(label)}</h2></div>\n' + "\n".join(parts) + details
        tabs.append((tab, label, body))

    tab_html, view_html = [], []
    for n, (tab, label, body) in enumerate(tabs):
        on = n == 0
        tab_html.append(f'<button class="tab" role="tab" type="button" id="tab-{tab}" aria-controls="view-{tab}" '
                        f'aria-selected="{"true" if on else "false"}" tabindex="{0 if on else -1}" data-tab="{tab}">{esc(label)}</button>')
        view_html.append(f'<section class="view" role="tabpanel" id="view-{tab}" aria-labelledby="tab-{tab}"'
                         f'{"" if on else " hidden"}>\n{body}\n</section>')
    released = notes["meta"][FM_RELEASED]
    eyebrow = f"Code Copilot Team · released {released}" if released else "Code Copilot Team · in preparation"
    return fill(template, template_path, {
        "title": esc(f"CCT {version} Release Map"),
        "version": esc(version),
        "previous": esc(previous),
        "eyebrow": esc(eyebrow),
        "tabs": "\n".join(tab_html),
        "views": "\n".join(view_html),
    })


# ── the command ──────────────────────────────────────────────────────────


def shown(path: Path) -> str:
    """A path as a message shows it: from the working directory when it is under it."""
    try:
        return str(path.resolve().relative_to(Path.cwd().resolve()))
    except ValueError:
        return str(path)


def version_key(path: Path) -> tuple[int, ...]:
    return tuple(int(x) for x in path.stem.split("."))


def notes_files(notes_dir: Path) -> list[Path]:
    if not notes_dir.is_dir():
        return []  # no release in preparation
    files = sorted(notes_dir.glob("*.md"))
    for f in files:
        if not VERSION_RE.match(f.stem):
            raise ReleaseMapError(f, "a notes file is named <version>.md, as in 2.3.0.md")
    return sorted(files, key=version_key)


def cmd_render(args: argparse.Namespace) -> int:
    notes_path = Path(args.notes_dir) / f"{args.version}.md"
    notes = read_notes(notes_path)
    if notes["frozen"]:
        raise ReleaseMapError(notes_path, f"frozen: true: the {args.version} page is a record and is not written again")
    page = render(Path(args.template), notes, Path(args.changelog), Path(args.catalog), read_repo_url(Path(args.package)))
    sys.stdout.buffer.write(page.encode("utf-8"))
    return 0


def cmd_check(args: argparse.Namespace) -> int:
    repo_url = read_repo_url(Path(args.package))
    out_dir = Path(args.out_dir)
    compared = frozen = 0
    stale: list[str] = []
    for notes_path in notes_files(Path(args.notes_dir)):
        version = notes_path.stem
        page_path = out_dir / PAGE_NAME.format(version=version)
        rewrite = f"{COMMAND} {version}"
        notes = read_notes(notes_path)
        if notes["frozen"]:
            frozen += 1
            if not page_path.is_file():
                stale.append(f"[MISSING] {shown(page_path)}: {version} is frozen and its page is not there. "
                             f"Restore it from git; {COMMAND} does not write a frozen page.")
            continue
        compared += 1
        want = render(Path(args.template), notes, Path(args.changelog), Path(args.catalog), repo_url)
        if not page_path.is_file():
            stale.append(f"[MISSING] {shown(page_path)} does not exist. Run: {rewrite}")
            continue
        try:
            have = page_path.read_bytes().decode("utf-8")
        except UnicodeDecodeError as exc:
            stale.append(f"[UNREADABLE] {shown(page_path)} is not UTF-8 ({exc.reason} at byte {exc.start}), "
                         f"so it is not a page this command wrote. Look at it before you run: {rewrite}")
            continue
        if have != want:
            diff = list(difflib.unified_diff(have.splitlines(), want.splitlines(), shown(page_path), "from the sources", lineterm=""))
            more = f"\n  ... {len(diff) - DIFF_LINES} more diff lines" if len(diff) > DIFF_LINES else ""
            stale.append(f"[STALE] {shown(page_path)} differs from its sources. Run: {rewrite}\n"
                         + "\n".join(diff[:DIFF_LINES]) + more)
    for msg in stale:
        print(msg, file=sys.stderr)
    pages = "no page" if compared == 0 else f"{compared} page{'s' if compared != 1 else ''}"
    tag = "[FAIL]" if stale else "[OK]"
    print(f"{tag} release maps: compared {pages}, {frozen} frozen", file=sys.stderr)
    return 1 if stale else 0


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="release_map.py")
    sub = parser.add_subparsers(dest="mode", required=True)
    for mode in ("render", "check"):
        p = sub.add_parser(mode)
        if mode == "render":
            p.add_argument("version")
        else:
            p.add_argument("--out-dir", required=True)
        for opt in ("--template", "--notes-dir", "--changelog", "--catalog", "--package"):
            p.add_argument(opt, required=True)
    args = parser.parse_args(argv)
    try:
        return cmd_render(args) if args.mode == "render" else cmd_check(args)
    except ReleaseMapError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
