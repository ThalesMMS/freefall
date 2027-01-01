"""Drive hands-free listening through the owner's normal session messages."""

import asyncio
import json
from unittest.mock import AsyncMock

from freefall.config import Config
from freefall.server.session import HEADER, Session


def test_confirmed_live_routes_only_an_addressed_complete_request(monkeypatch, tmp_path):
    speech = "http://127.0.0.1:9011/v1"
    monkeypatch.setenv("FREEFALL_REMOTE_STT_BASE_URL", speech)
    monkeypatch.setenv("FREEFALL_OPENAI_COMPATIBLE_BASE_URL", "http://127.0.0.1:9012/v1")
    monkeypatch.setenv("FREEFALL_LIVE_WAKE_WORD", "Freefall")

    async def run():
        cfg = Config(
            provider="openai-compatible:vision", stt="remote-stt:whisper", decider="local", data_dir=str(tmp_path)
        )
        session = Session(cfg)
        session.owner = True
        session.start = AsyncMock()
        session.emit = AsyncMock()
        try:
            settings = {"provider": "speech-planner", "speech_url": speech}
            await session.receive(json.dumps({"type": "live.start", "data": settings}))
            live = session.live
            assert live is not None, session.emit.await_args_list
            live.stt.transcribe = AsyncMock(
                side_effect=["open the report file", "Freefall, open", "Freefall, open the report file"]
            )
            for seq in range(3):
                packet = HEADER.pack(4, 0, seq) + b"\x00\x40" * 12000 + bytes(48000)
                await session.receive(packet)
                await live.pending
                if seq < 2:
                    session.start.assert_not_awaited()
            session.start.assert_awaited_once_with("open the report file", user=True)
            await session.receive('{"type":"live.stop","data":{}}')
            assert session.live is None
        finally:
            await session.close()

    asyncio.run(run())
