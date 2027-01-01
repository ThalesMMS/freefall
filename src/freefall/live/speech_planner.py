"""Hands-free turns for a vision planner paired with a separate speech server."""

from __future__ import annotations

import asyncio
import os
import re

from ..audio.stt import make_stt
from ..audio.utterance import clean_transcript, is_stop
from ..audio.vad import EnergyVAD
from ..audio.voice import VoicePipeline
from ..config import split_spec
from ..decide.local import LocalDecider


class SpeechPlanner:
    """Segment PCM locally. Only addressed speech can start a normal planner task."""

    name = "speech-planner"
    idle_seconds = 10 * 60
    max_fps = 0  # Only the normal planner requests frames.

    audio_overrun = False

    @property
    def backend(self):
        """This agent handles the audio itself, without a realtime model."""
        return self

    def __init__(self, session):
        self.session = session
        cfg = session.cfg
        if split_spec(cfg.provider)[0] != "openai-compatible" or split_spec(cfg.stt)[0] != "remote-stt":
            raise ValueError("Select a compatible vision model and remote speech server first")
        for vendor in ("openai-compatible", "remote-stt"):
            if not cfg.base_url(vendor):  # validates HTTP permission separately for each destination
                raise ValueError(f"Missing address for {vendor}")
        self.wake_word = " ".join(os.getenv("FREEFALL_LIVE_WAKE_WORD", "").split()) or "Freefall"
        self.wake = re.compile(rf"^{re.escape(self.wake_word)}(?!\w)[\s,.:!?-]*", re.IGNORECASE)
        self.stt = make_stt(cfg.stt, cfg)
        self.vad = self._new_vad()
        # Never send candidate transcripts to a remote decider or collect VoiceEvents.
        self.voice = VoicePipeline(self.stt, LocalDecider())
        self.paused = False
        self.pending = None
        self.job = None
        self.deadline = session.clock.now() + self.idle_seconds
        self.timer = asyncio.create_task(self._idle_timeout())

    @staticmethod
    def _new_vad():
        return EnergyVAD(rate=24000, hangover_ms=700, min_db=-52, margin_db=9)

    async def _idle_timeout(self):
        while self.session.live is self:
            remaining = self.deadline - self.session.clock.now()
            if remaining <= 0:
                await self.session.live_stop(reason="Live stopped after 10 minutes without a request.")
                return
            await asyncio.sleep(remaining)

    def _listening(self):
        s = self.session
        return s.live is self and not self.paused and s.clock.now() < self.deadline and not s.guard_tripped()

    async def enter_safety_pause(self, *, reason="confirm"):
        """A reply to a confirmation is never another voice request."""
        self.paused = True
        self.cancel_tools()

    async def exit_safety_pause(self, *, approved):
        self.paused = False

    def feed_audio(self, pcm: bytes):
        if not self._listening():
            return
        # Fixed windows also bound the VAD's pre-roll for large audio packets.
        for offset in range(0, len(pcm), 960):
            for event in self.vad.feed(pcm[offset : offset + 960]):
                # The VAD also ends at a hard cap, potentially mid-sentence.
                if event.kind != "end" or len(event.pcm) >= self.vad.rate * 2 * self.vad.max_utterance_s:
                    continue
                if self.pending is not None and not self.pending.done():
                    continue  # Never queue stale commands behind a slow request.
                self.pending = asyncio.create_task(self._turn(event.pcm))

    async def _turn(self, pcm):
        s = self.session
        try:
            if not self._listening():
                return
            text = clean_transcript(await self.stt.transcribe(pcm, 24000))
            del pcm
            if not self._listening() or asyncio.current_task().cancelling():
                return
            wake = self.wake.match(text)
            if not wake:
                return
            request = text[wake.end() :].strip()
            if not request:
                return
            if is_stop(request):
                await s.stop()
                return
            score, _ = await self.voice.complete_request_probability(request)
            if score is None or score < self.voice.act_threshold:
                return
            if not self._listening() or asyncio.current_task().cancelling():
                return
            if s.turn_busy():
                await s.emit("error", code="busy", message="Wait for the current task or say stop.")
                return
            await s.emit("live.transcript", role="user", text=text[:400], final=True)
            if not self._listening() or asyncio.current_task().cancelling():
                return
            s.request_pointer = None
            await s.start(request, user=True)
            self.job = s.job
            self.deadline = s.clock.now() + self.idle_seconds
        except Exception:
            await s.emit("error", code="audio", message="Cannot transcribe or start the spoken request.")

    def cancel_tools(self, *, reply_queued=False):
        self.vad = self._new_vad()
        if self.pending and self.pending is not asyncio.current_task():
            self.pending.cancel()
            return [self.pending]
        return []

    async def close(self):
        self.cancel_tools()
        if self.timer is not asyncio.current_task():
            self.timer.cancel()
            await asyncio.gather(self.timer, return_exceptions=True)
        if self.pending and self.pending is not asyncio.current_task():
            await asyncio.gather(self.pending, return_exceptions=True)
        if self.job is not None and self.job is self.session.job and not self.job.done():
            await self.session.stop()
