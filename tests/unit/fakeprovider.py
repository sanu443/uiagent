"""A fake provider conversation for Studio tests: replays canned agent turns and records what was sent.

Inject it as the server's `conversation_factory`:

    fake = FakeProvider(["first answer", [{"type": "tool", ...}, {"type": "text", "text": "..."}]])
    httpd.conversation_factory = fake.factory

A canned turn is a string (one text event) or a list of provider events (providers.py docstring); `done` is
added. A callable in a turn's list is called at that point (a test looking at Studio mid-turn). Each conversation the server opens is recorded in `fake.conversations` with its system prompt and the
messages it was sent, so a test can assert on what reached the provider (e.g. the earlier turns on resume).
A conversation opened with `uiagent.studio.chats.SUMMARY_SYSTEM` (condensing a long chat) answers `summary`.
"""


class _Proc:
    def __init__(self):
        self.up = True

    def alive(self):
        return self.up


class FakeConversation:
    def __init__(self, fake, system, tools, model):
        self.fake, self.system, self.tools, self.model = fake, system, list(tools), model
        self.sent: list = []
        self.cancelled = False
        self.proc = None
        self.models, self.current_model = [], model

    def start(self):
        self.proc = _Proc()

    def send(self, text):
        from uiagent.studio.chats import SUMMARY_SYSTEM
        self.sent.append(text)
        self.cancelled = False
        if self.system == SUMMARY_SYSTEM:
            turn = self.fake.summary
        else:
            if not self.fake.turns:
                raise AssertionError(f"no canned turn left for: {text[:80]!r}")
            turn = self.fake.turns.pop(0)
        for ev in ([{"type": "text", "text": turn}] if isinstance(turn, str) else turn):
            if callable(ev):            # a test's look at Studio in the middle of the turn
                ev()
                continue
            if self.cancelled:
                break
            yield ev
        yield {"type": "done", "stats": {"seconds": 0.1}}

    def cancel(self):
        self.cancelled = True

    def close(self):
        if self.proc:
            self.proc.up = False


class FakeProvider:
    def __init__(self, turns=(), summary="SUMMARY: earlier turns condensed."):
        self.turns = list(turns)
        self.summary = summary
        self.conversations: list = []

    def factory(self, app, provider, model, tools, system):
        conv = FakeConversation(self, system, tools, model)
        self.conversations.append(conv)
        return conv

    @property
    def chat_convs(self):
        from uiagent.studio.chats import SUMMARY_SYSTEM
        return [c for c in self.conversations if c.system != SUMMARY_SYSTEM]
