"""Online research in the App Model: what the web says about the app, kept apart from what was observed.

Stored in knowledge.json under `online` (one store, like the rest of the App Model's meaning):

    "online": {"topics":  {<name>: {"summary", "sources": [<source id>], "status": "unverified", "updated"}},
               "sources": {<id>: {"url", "title", "date", "retrieved", "status": "unverified",
                                  "facts": [{"text", "status": "unverified"}]}}}

and rendered as a progressive-disclosure tree the agent reads top-down (never edited by hand):

    online/index.md              the topics, one line each, linked from the app index
    online/topics/<topic>.md     the topic's summary and its source notes
    online/sources/<source>.md   one source: URL, date, short facts, each `unverified`

Only short notes are kept: a summary of at most SUMMARY_CHARS, at most FACTS facts of at most FACT_CHARS each
per source; anything else an answer carries (page text, HTML) is dropped, so no article is ever dumped into the
App Model. URLs must be http(s). Everything is `unverified` until Exploration observes it; an App Model import
merges topics and sources by Knowledge status (explore/exchange.py).
"""
from __future__ import annotations

import hashlib
import re
import time
from urllib.parse import urlparse

from .appmodel import _write, slug

SUMMARY_CHARS = 600
FACT_CHARS = 240
FACTS = 12
SOURCES = 8
TOPICS = 15


def _clip(text, n: int) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def source_id(url: str) -> str:
    u = urlparse(url)
    return f"{slug(u.netloc + u.path)[:40]}-{hashlib.sha1(url.encode()).hexdigest()[:6]}"


def store(model) -> dict:
    on = model.knowledge.setdefault("online", {})
    on.setdefault("topics", {})
    on.setdefault("sources", {})
    return on


def add(model, answer: dict) -> dict:
    """Merge a research answer `{purpose?, topics: [{name, summary, sources: [{url, title, date, facts}]}]}` into
    the App Model (not saved). Items already observed keep their status and text. Returns counts."""
    if not isinstance(answer, dict) or not isinstance(answer.get("topics"), list):
        raise ValueError("research answer: topics must be a list")
    on, today = store(model), time.strftime("%Y-%m-%d")
    n = {"topics": 0, "sources": 0, "facts": 0}
    for t in answer["topics"][:TOPICS]:
        if not isinstance(t, dict) or not str(t.get("name") or "").strip():
            continue
        name = _clip(t["name"], 80)
        ids = []
        for s in (t.get("sources") or [])[:SOURCES]:
            sid = add_source(on, s, today)
            if sid:
                ids.append(sid)
                n["sources"] += 1
                n["facts"] += len(on["sources"][sid]["facts"])
        topic = on["topics"].get(name)
        if topic and topic.get("status") not in (None, "unverified"):
            topic["sources"] = list(dict.fromkeys(topic.get("sources", []) + ids))
        else:
            old = (topic or {}).get("sources", [])
            on["topics"][name] = {"summary": _clip(t.get("summary"), SUMMARY_CHARS) or (topic or {}).get("summary", ""),
                                  "sources": list(dict.fromkeys(old + ids)), "status": "unverified", "updated": today}
        n["topics"] += 1
    purpose = _clip(answer.get("purpose"), SUMMARY_CHARS)
    if purpose and not model.knowledge.get("purpose"):
        model.knowledge["purpose"] = purpose
        model.knowledge["purpose_from"] = "online"
    return n


def add_source(on: dict, s, today: str):
    """One source note from an answer item; None when it has no http(s) URL."""
    if not isinstance(s, dict):
        return None
    url = str(s.get("url") or "").strip()
    if urlparse(url).scheme not in ("http", "https") or not urlparse(url).netloc:
        return None
    sid = source_id(url)
    facts = [_clip(f, FACT_CHARS) for f in (s.get("facts") or []) if isinstance(f, str) and f.strip()][:FACTS]
    cur = on["sources"].get(sid)
    if cur and cur.get("status") not in (None, "unverified"):
        return sid                                           # observed since: keep it
    known = {f["text"] for f in (cur or {}).get("facts", [])}
    on["sources"][sid] = {"url": url, "title": _clip(s.get("title") or url, 120), "date": _clip(s.get("date"), 30),
                          "retrieved": today, "status": "unverified",
                          "facts": (cur or {}).get("facts", []) + [{"text": f, "status": "unverified"}
                                                                   for f in facts if f not in known]}
    return sid


# ------------------------------------------------------------------------------------------- rendering

def render(model) -> None:
    on = model.knowledge.get("online") or {}
    if not on.get("topics") and not on.get("sources"):
        return
    root = model.dir / "online"
    _write(root / "index.md", render_index(model))
    for name in on.get("topics", {}):
        _write(root / "topics" / f"{slug(name)}.md", render_topic(model, name))
    for sid in on.get("sources", {}):
        _write(root / "sources" / f"{sid}.md", render_source(model, sid))


def index_lines(model) -> list:
    """The app index's pointer to the online subtree (empty when there is none)."""
    on = model.knowledge.get("online") or {}
    if not on.get("topics"):
        return []
    return ["", "## Online research", "",
            f"What the web says about the app, all `unverified` until observed: [online/index.md](online/index.md) "
            f"({len(on['topics'])} topics)."]


def render_index(model) -> str:
    on = model.knowledge["online"]
    out = [f"# Online research: {model.app}", "", "[← app index](../index.md)", "",
           "Found on the web, not observed in the app: every fact is `unverified` until Exploration confirms it. "
           "Open only the topic your task needs.", "", "## Topics", ""]
    for name, t in on.get("topics", {}).items():
        out.append(f"- [{name}](topics/{slug(name)}.md): {t.get('summary', '')} `{t.get('status', 'unverified')}`")
    return "\n".join(out) + "\n"


def render_topic(model, name: str) -> str:
    on = model.knowledge["online"]
    t = on["topics"][name]
    out = [f"# Topic: {name}", "", "[← online research](../index.md)", "", t.get("summary") or "No summary.",
           "", f"Status: `{t.get('status', 'unverified')}`", "", "## Sources", ""]
    for sid in t.get("sources", []):
        s = on["sources"].get(sid)
        if s:
            out.append(f"- [{s['title']}](../sources/{sid}.md) {s.get('date') or ''} ({len(s['facts'])} facts)".rstrip())
    if not t.get("sources"):
        out.append("None recorded.")
    return "\n".join(out) + "\n"


def render_source(model, sid: str) -> str:
    s = model.knowledge["online"]["sources"][sid]
    topics = [n for n, t in model.knowledge["online"]["topics"].items() if sid in t.get("sources", [])]
    out = [f"# Source: {s['title']}", "", "[← online research](../index.md)"
           + "".join(f" · [{n}](../topics/{slug(n)}.md)" for n in topics), "",
           f"- URL: {s['url']}", f"- Published: {s.get('date') or 'unknown'}", f"- Read on: {s.get('retrieved', '')}",
           f"- Status: `{s.get('status', 'unverified')}`", "", "## Facts", ""]
    out += [f"- {f['text']} `{f.get('status', 'unverified')}`" for f in s.get("facts", [])] or ["None recorded."]
    return "\n".join(out) + "\n"
