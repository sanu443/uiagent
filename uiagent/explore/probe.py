"""Required-field probe: measure which fields of a form are required, deterministically.

For a form State (inputs plus a gate button: Next, Finish, OK …) the probe reaches the State fresh,
fills every empty input with a sample, then varies one field at a time and watches the gates'
enabled flags and any new text (an error message). It never presses a gate. Per field it writes
into the State's `fields` in graph.json (crawler-side, so it works with no agent):

    {"required": true | false | null, "source": "measured", "accepted": [...], "rejected": [{"value", "error"}]}

`required` is null when even the all-filled form keeps every gate disabled (nothing to measure).
Afterwards the form is dismissed with Cancel.
"""
from __future__ import annotations

import re

from .backend import find_control, label_of, own_controls

GATES = re.compile(r"^(next\s*>?|finish|ok|create|save|apply|apply and close|done)$", re.I)
PROBE_VALUES = ["bad/name?", "has space"]


def inputs_of(win) -> list:
    return [c for c in own_controls(win) if c.role in ("edit", "combobox") and "value" in c.patterns
            and not c.readonly and c.enabled and label_of(c)]


def gates_of(win) -> dict:
    return {label_of(c): c.enabled for c in own_controls(win) if c.role == "button" and GATES.match(label_of(c))}


def texts_of(win) -> set:
    return {c.name for c in own_controls(win) if c.role == "text" and c.name}


def is_form(state: dict) -> bool:
    ctl = state.get("controls", [])
    return any(c["role"] in ("edit", "combobox") and "set_value" in c["actions"] for c in ctl) \
        and any(c["role"] == "button" and GATES.match(c["label"]) for c in ctl)


class Probe:
    def __init__(self, crawler):
        self.c = crawler
        self.values = list(crawler.prof.get("probe_values", PROBE_VALUES))

    def forms(self) -> list:
        g = self.c.m.graph
        return [sid for sid, s in g["states"].items() if sid != g.get("home") and is_form(s) and not s.get("fields")]

    def run(self, sid: str) -> bool:
        c = self.c
        item = {"id": f"{sid}|probe", "state": sid, "kind": "next", "label": "", "role": ""}
        c.go_home()
        win, _ = c.reach(item)
        if win is None:
            return False
        hwnd = win.hwnd
        labels = [label_of(n) for n in inputs_of(win)]
        for lab in labels:                       # all filled: the reference point
            node = find_control(win, "edit", lab) or find_control(win, "combobox", lab)
            if node is not None and not (node.value or "").strip():
                win = self.set(win, node, c.input_value(win, lab))
        full_gates, full_texts = gates_of(win), texts_of(win)
        measurable = any(full_gates.values())
        out = {}
        for lab in labels:
            node = find_control(win, "edit", lab) or find_control(win, "combobox", lab)
            if node is None:
                continue
            keep = node.value or ""
            rec = {"required": None, "source": "measured", "accepted": [], "rejected": []}
            if keep and not node.password:
                rec["accepted"].append(keep)
            win = self.set(win, find_control(win, node.role, lab), "")
            if measurable:
                rec["required"] = any(full_gates.get(k) and not v for k, v in gates_of(win).items())
            new = texts_of(win) - full_texts
            if new:
                rec["rejected"].append({"value": "", "error": "; ".join(sorted(new))})
            for v in self.values:
                win = self.set(win, find_control(win, node.role, lab), v)
                new = texts_of(win) - full_texts
                closed = any(full_gates.get(k) and not e for k, e in gates_of(win).items())
                if new or closed:
                    rec["rejected"].append({"value": v, "error": "; ".join(sorted(new)) or "gate disabled"})
                else:
                    rec["accepted"].append(v)
            win = self.set(win, find_control(win, node.role, lab), keep)
            out[lab] = rec
            if win.hwnd != hwnd:
                break
        c.m.graph["states"][sid]["fields"] = out
        c.go_home()
        return True

    def set(self, win, node, value):
        c = self.c
        if node is None:
            return win
        before = c.b.snapshot()
        c.act(node, "set_value", value)
        c.report["probe_actions"] = c.report.get("probe_actions", 0) + 1
        after = c.observe(before, win.hwnd)
        return next((w for w in after.children if w.hwnd == win.hwnd), win)
