"""Test the same command and output that the Mac connection buttons use."""

import re

import httpx

from freefall import cli


def test_check_speech_credentials_then_retry_without_contacting_vision(monkeypatch, capsys):
    speech = "http://127.0.0.1:9011/v1"
    monkeypatch.setenv("FREEFALL_REMOTE_STT_BASE_URL", speech)
    monkeypatch.setenv("FREEFALL_OPENAI_COMPATIBLE_BASE_URL", "http://127.0.0.1:9012/v1")
    monkeypatch.setenv("OPENAI_COMPATIBLE_API_KEY", "vision-only")
    calls = []

    async def reply(self, request):
        assert str(request.url) == f"{speech}/audio/transcriptions"
        calls.append(request.headers["authorization"])
        if calls[-1] == "Bearer old":
            return httpx.Response(401, json={"error": "private server detail"})
        return httpx.Response(200, json={"text": ""})

    monkeypatch.setattr(httpx.AsyncHTTPTransport, "handle_async_request", reply)
    for key, expected in (("old", "http 401"), ("replaced", r"ok \d+")):
        monkeypatch.setenv("REMOTE_STT_API_KEY", key)
        try:
            status = cli.main(["test-connection", "stt", "--model=whisper"])
        except SystemExit as exc:
            status = exc.code
        result = capsys.readouterr()
        assert status == 0, result.err
        assert result.err == ""
        assert re.fullmatch(expected, result.out.strip())
    assert calls == ["Bearer old", "Bearer replaced"]
