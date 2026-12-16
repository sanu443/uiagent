"""The Markdown files route a reader: no link between them is broken, and the headless topics are at most three reads from AGENTS.md."""
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
GUIDES = [*ROOT.glob("*.md"), *(ROOT / "docs").rglob("*.md"), ROOT / "workspace" / "AGENTS.md"]


def _text(path: Path) -> str:
    """Without code, where brackets are no links."""
    return re.sub(r"```.*?```|`[^`\n]*`", lambda m: "" if "\n" in m[0] else m[0].strip("`"),
                  path.read_text(encoding="utf-8"), flags=re.S)


def _links(path: Path) -> list:
    return [x for x in re.findall(r"\]\(([^)\s]+)\)", _text(path)) if not re.match(r"[a-z]+:", x)]


def _anchors(path: Path) -> set:
    """As GitHub makes them from the headings."""
    return {re.sub(r"[^\w\- ]", "", h.lower()).replace(" ", "-") for h in re.findall(r"^#+ (.+)$", _text(path), flags=re.M)}


def broken(path: Path) -> list:
    out = []
    for link in _links(path):
        file, _, anchor = link.partition("#")
        target = (path.parent / file).resolve() if file else path
        if not target.exists() or anchor and anchor not in _anchors(target):
            out.append(link)
    return out


@pytest.mark.parametrize("path", GUIDES, ids=lambda p: p.relative_to(ROOT).as_posix())
def test_no_link_is_broken(path):
    assert broken(path) == []


def test_a_broken_link_or_anchor_is_found(tmp_path):
    (tmp_path / "b.md").write_text("# One thing: `x`\n", encoding="utf-8")
    a = tmp_path / "a.md"
    a.write_text("[1](b.md#one-thing-x) [2](b.md#two) [3](c.md) [4](https://x.y/z)", encoding="utf-8")
    assert broken(a) == ["b.md#two", "c.md"]


def test_the_headless_topics_are_three_reads_away():
    """AGENTS.md, then the headless page, then the guide."""
    headless = ROOT / "docs" / "headless.md"
    assert "docs/headless.md" in _links(ROOT / "AGENTS.md")
    assert {"commands.md", "terminal.md", "background.md", "conversations.md", "workflow.md", "run-log.md", "manual.md"} <= set(_links(headless))
    assert len(headless.read_text(encoding="utf-8").splitlines()) < 50
