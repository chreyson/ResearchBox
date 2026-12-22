import json

from researchbox_cli import main


class FakeResponse:
    def __init__(self, payload=None, status_code=200, text="", lines=None):
        self.payload = payload
        self.status_code = status_code
        self.text = text
        self.lines = lines or []

    def json(self):
        if self.payload is None:
            raise ValueError("not json")
        return self.payload

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return None

    def iter_lines(self):
        return iter(self.lines)


class FakeClient:
    last = None

    def __init__(self, *args, **kwargs):
        self.requests = []
        FakeClient.last = self

    def close(self):
        return None

    def request(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        if url.endswith("/api/health"):
            return FakeResponse({"ok": True, "papers": 0, "providers": 0})
        if url.endswith("/api/search"):
            return FakeResponse({"items": [], "warnings": {}, "terms": [kwargs["json"]["q"]]})
        if url.endswith("/api/storage"):
            return FakeResponse({"path": "data", "editable": True})
        if url.endswith("/api/papers/paper-1/chat"):
            return FakeResponse({"answer": "ok", "conversation_id": "agent-1"})
        return FakeResponse({"ok": True})

    def stream(self, method, url, **kwargs):
        self.requests.append((method, url, kwargs))
        return FakeResponse(
            lines=[
                json.dumps({"step": {"label": "读取", "pages": []}}, ensure_ascii=False),
                json.dumps({"delta": "第一段"}, ensure_ascii=False),
                json.dumps({"delta": "第二段"}, ensure_ascii=False),
                json.dumps({"message": {"answer": "第一段第二段", "conversation_id": "agent-1"}}, ensure_ascii=False),
            ]
        )


def test_cli_json_health_and_search(monkeypatch, capsys):
    import researchbox_cli

    monkeypatch.setattr(researchbox_cli.httpx, "Client", FakeClient)
    assert main(["health", "--json", "--url", "http://example.test"]) == 0
    health = json.loads(capsys.readouterr().out)
    assert health == {"ok": True, "url": "http://example.test", "papers": 0, "providers": 0}

    assert main(["search", "urban heat", "--ai", "--json"]) == 0
    search = json.loads(capsys.readouterr().out)
    assert search["terms"] == ["urban heat"]
    assert FakeClient.last.requests[-1][2]["json"]["ai"] is True


def test_cli_read_stream_and_json(monkeypatch, capsys):
    import researchbox_cli

    monkeypatch.setattr(researchbox_cli.httpx, "Client", FakeClient)
    assert main(["read", "paper-1", "总结", "--conversation", "agent-1"]) == 0
    assert capsys.readouterr().out == "第一段第二段\n"

    assert main(["read", "paper-1", "总结", "--json"]) == 0
    message = json.loads(capsys.readouterr().out)
    assert message["conversation_id"] == "agent-1"
    request = FakeClient.last.requests[-1]
    assert request[2]["json"]["conversation_id"] == "legacy"


def test_cli_chat_json(monkeypatch, capsys):
    import researchbox_cli

    monkeypatch.setattr(researchbox_cli.httpx, "Client", FakeClient)
    assert main(["chat", "paper-1", "问题", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["answer"] == "ok"


def test_agent_id_is_default_conversation(monkeypatch, capsys):
    import researchbox_cli

    monkeypatch.setattr(researchbox_cli.httpx, "Client", FakeClient)
    monkeypatch.setenv("RESEARCHBOX_AGENT_ID", "literature-agent")
    assert main(["read", "paper-1", "问题", "--json"]) == 0
    capsys.readouterr()
    assert FakeClient.last.requests[-1][2]["json"]["conversation_id"] == "literature-agent"


def test_cli_generic_api(monkeypatch, capsys):
    import researchbox_cli

    monkeypatch.setattr(researchbox_cli.httpx, "Client", FakeClient)
    assert main(["api", "GET", "storage", "--json"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["editable"] is True
    assert FakeClient.last.requests[-1][1].endswith("/api/storage")


def test_cli_ocr(monkeypatch, capsys):
    import researchbox_cli

    monkeypatch.setattr(researchbox_cli.httpx, "Client", FakeClient)
    for flag, verb in [("--status", "GET"), ("--install", "POST"), ("--stop", "DELETE")]:
        assert main(["papers", "ocr", "scan", flag, "--json"]) == 0
        assert json.loads(capsys.readouterr().out)["ok"]
        method, url, kwargs = FakeClient.last.requests[-1]
        assert method == verb and url.endswith("/api/papers/scan/ocr")
        if verb == "POST":
            assert kwargs["json"] == {"install": True, "retry_empty": False}
