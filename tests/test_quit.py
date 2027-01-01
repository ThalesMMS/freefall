import asyncio

import pytest

from freefall.brain.prompt import system_prompt
from freefall.commands import GUIDE_VERBS, MUTATING, Command, parse_line
from freefall.safety.gate import CHECK_VERBS, SafetyGate, Verdict
from brain_host import as_brain_host
from test_background_recovery import planner, refuse
from test_server import ack, client, send, until


def test_quit_is_a_mac_client_action():
    cmd = parse_line('quit "Δ42 🎨"')
    assert isinstance(cmd, Command) and cmd.args["text"] == "Δ42 🎨"
    assert cmd.verb in MUTATING & CHECK_VERBS and cmd.verb not in GUIDE_VERBS
    assert 'quit "Name"' in system_prompt(platform="macos", app_client=True)
    assert 'quit "Name"' not in system_prompt(platform="macos")
    assert 'quit "Name"' not in system_prompt(platform="macos", app_client=True, guide=True)
    assert 'quit "Name"' not in system_prompt(platform="linux", app_client=True)


@pytest.mark.parametrize("arg", ["", "X", '""', '"   "', '"/tmp/X"', r'"X\nY"', '"X'])
def test_invalid_quit(arg):
    assert not isinstance(parse_line(f"quit {arg}"), Command)


@pytest.mark.parametrize("pending", [False, True])
def test_background_quit_waits_for_client(monkeypatch, pending):
    as_brain_host(monkeypatch, "macos")
    seen = []
    planner(monkeypatch, [['quit "Δ42"', 'done "OK"']], seen)

    async def run():
        async with client("background", platform="macos") as (ws, s):
            s.cfg.provider = "openrouter:test/planner"
            await send(ws, "input.text.append", text="Δ42")
            q = await until(ws, "confirm.request")
            assert q["summary"] == 'quit "Δ42"'
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=True)
            cmd = (await until(ws, "computer.commands"))["cmds"][0]
            assert cmd["confirmed"] is True and cmd["cmd_id"] == q["cmd_id"]
            assert cmd["line"] == 'quit "Δ42"' and cmd["mode"] == "background"
            if pending:
                await refuse(ws, cmd, "quit_pending")
                await until(ws, "task.updated", state="stopped")
            else:
                await ack(ws, cmd)
                last = (await until(ws, "computer.commands"))["cmds"][0]
                assert last["line"] == 'done "OK"'
                await ack(ws, last)
                await until(ws, "task.updated", state="done")

    asyncio.run(run())


@pytest.mark.parametrize("profile", ["main", "floor"])
@pytest.mark.parametrize("confirmations", [True, False])
def test_quit_without_a_confirmation_ui_is_denied(monkeypatch, profile, confirmations):
    as_brain_host(monkeypatch, "macos")
    gate = SafetyGate(None, platform="macos", live=True, profile=profile, confirmations=confirmations)
    cmd = parse_line('quit "TextEdit"')

    async def run():
        question = await gate.assess(cmd)
        assert question.action == "confirm" and question.force
        for initial in (question, Verdict("allow", "otherwise safe")):
            verdict = await gate.finalize(cmd, initial)
            assert verdict.action == "deny" and verdict.declined and not verdict.confirmed

    asyncio.run(run())


@pytest.mark.parametrize("mode", ["background", "drive"])
@pytest.mark.parametrize("approve", [True, False])
def test_direct_quit_requires_approval_even_with_confirmations_off(monkeypatch, mode, approve):
    as_brain_host(monkeypatch, "macos")
    line = 'quit "TextEdit"'

    async def run():
        async with client("background", platform="macos", confirmations=False) as (ws, s):
            if mode == "drive":
                await send(ws, "client.state", drive_consent=True)
                await send(ws, "bad")
                await until(ws, "error")
                await s.call("set_mode", mode=mode)
            work = asyncio.create_task(s.call("act", lines=[line]))
            q = await until(ws, "confirm.request")
            assert q["summary"] == line
            await send(ws, "confirm.reply", confirm_id=q["confirm_id"], approved=approve)
            if approve:
                cmd = (await until(ws, "computer.commands"))["cmds"][0]
                assert cmd["line"] == line and cmd["mode"] == mode
                assert cmd["cmd_id"] == q["cmd_id"] and cmd["confirmed"] is True
                await ack(ws, cmd)
                assert await work == [f"{line} (ok)"]
            else:
                assert "denied" in (await work)[-1]

    asyncio.run(run())


@pytest.mark.parametrize("key", ["mouse", "cmd"])
def test_quit_while_holding_input_is_denied(monkeypatch, key):
    as_brain_host(monkeypatch, "macos")
    gate = SafetyGate(None, platform="macos", live=True)
    cmd = parse_line('quit "TextEdit"')
    assert asyncio.run(gate.assess(cmd, held=[key])).action == "deny"


def test_only_macos_quits_apps(monkeypatch):
    as_brain_host(monkeypatch, "linux")
    gate = SafetyGate(None, platform="linux", live=True)
    assert asyncio.run(gate.assess(parse_line('quit "TextEdit"'))).action == "deny"


def test_background_prefers_the_named_app_to_cmd_q(monkeypatch):
    from test_brain import make

    as_brain_host(monkeypatch, "macos")
    brain, *_ = make([], platform="macos", app_client=True, background=True)
    assert brain.refuses(parse_line("press cmd+q"))
    assert not brain.refuses(parse_line('quit "TextEdit"'))
