import AppKit
import Testing
@testable import FreefallClient
@testable import FreefallCore

@Suite struct QuitTests {
    @Test func syntax() throws {
        let command = try #require(CommandParser.parse(#"quit "Δ42 🎨""#)?.command)
        #expect(command == .quit(target: "Δ42 🎨"))
        #expect(command.isMutating && !command.isGuideSafe)
        var held = HeldState()
        #expect(try EventPlanner.plan(command, mapping: nil, held: &held).isEmpty)
        for arg in ["", "X", #""""#, #""   ""#, #""/tmp/X""#, #""X\nY""#, #""X"#] {
            #expect(CommandParser.parse("quit " + arg)?.command == nil)
        }
    }

    @Test func onlyOneMatchingAppCanReceiveARequest() {
        var requests = 0
        let e = Executor(mode: .background, poster: RecordingPoster())
        let name = UUID().uuidString
        let target = QuitTarget(pid: -1, matches: { $0 == name }, request: { requests += 1; return true }, exited: { true })
        let command = Command.quit(target: name)
        e.quitTargets = { [target, target] }
        #expect(e.execute(command, mapping: nil, confirmed: true).error == "quit_ambiguous")
        e.quitTargets = { [target] }
        #expect(e.execute(.quit(target: String(name.prefix(4))), mapping: nil, confirmed: true).error == "quit_not_running")
        e.targetApp = UUID().uuidString
        #expect(e.execute(command, mapping: nil, confirmed: true).error == "off_target_app")
        e.targetApp = nil
        e.mode = .guide
        #expect(e.execute(command, mapping: nil, confirmed: true).error == Executor.guideRefusal)
        e.mode = .dryRun
        #expect(e.execute(command, mapping: nil).via == "dry-run")
        #expect(requests == 0)
        e.mode = .background
        #expect(e.execute(command, mapping: nil).error == "quit_unconfirmed")
        e.boundTarget = { ProcessIdentity(pid: -1, startSec: 1, startUsec: 2) }
        e.targetAlive = { _ in false }
        #expect(e.execute(command, mapping: nil, confirmed: true).error == "off_target_app")
        e.targetAlive = { _ in true }
        #expect(e.execute(command, mapping: nil, confirmed: true).quitCheck?() == true)
        #expect(requests == 1 && e.postedCount == 0)
        e.quitTargets = { [QuitTarget(pid: -2, matches: { _ in true }, request: { false }, exited: { false })] }
        e.mode = .drive
        e.boundTarget = { nil }
        #expect(e.execute(command, mapping: nil).error == "quit_unconfirmed")
        #expect(e.execute(command, mapping: nil, confirmed: true).error == "quit_refused")
    }

    @Test func refusesSelfAndHeldInput() {
        let e = Executor(mode: .background, poster: RecordingPoster())
        let target = QuitTarget(pid: e.ownPID, matches: { _ in true },
                                request: { Issue.record("Unexpected quit request"); return false },
                                exited: { false })
        e.quitTargets = { [target] }
        let command = Command.quit(target: "X")
        #expect(e.execute(command, mapping: nil, confirmed: true).error == "off_target_app")
        e.mode = .dryRun
        _ = e.execute(.hold(key: "shift"), mapping: nil)
        #expect(e.execute(command, mapping: nil, confirmed: true).error == "quit_input_held")
    }

    @Test func approvalIsBoundToOneCommand() {
        var approval = QuitApproval()
        func consume(_ command: WireCommand) -> Bool { approval.consume(command) }
        let line = #"quit "Example""#
        let request = ConfirmRequest(confirmID: "q", cmdID: "c", summary: line, countdown: 10)
        var cmd = WireCommand(cmdID: "c", line: line, mode: "background")
        cmd.confirmed = true
        #expect(!consume(cmd))
        approval.pending = request
        approval.answered(id: "q", approved: false)
        #expect(!consume(cmd))
        approval.pending = request
        approval.answered(id: "old", approved: true)
        #expect(!consume(cmd))
        approval.pending = request
        approval.answered(id: "q", approved: true)
        var other = cmd
        other.line = #"quit "Other""#
        #expect(!consume(other))
        approval.pending = request
        approval.answered(id: "q", approved: true)
        other = cmd
        other.cmd_id = "next"
        #expect(!consume(other))
        approval.pending = request
        approval.answered(id: "q", approved: true)
        #expect(consume(cmd))
        #expect(!consume(cmd))
    }

    @MainActor private func session() -> ClientSession {
        var cfg = SessionConfig()
        cfg.captureEnabled = false
        cfg.mode = .background
        return ClientSession(config: cfg)
    }

    @MainActor @Test func headlessAutoConfirmCannotQuit() {
        var cfg = SessionConfig()
        cfg.autoConfirm = true
        cfg.mode = .background
        cfg.captureEnabled = false
        let s = ClientSession(config: cfg)
        var cmd = WireCommand(cmdID: "c1", line: #"quit "X""#, mode: "background")
        cmd.confirmed = true
        s.executor.quitTargets = { Issue.record("Looked up a target without local approval"); return [] }
        var out: ExecOutcome?
        s.events.commandDone = { _, result in out = result }
        var reply: ConfirmReply?
        s.connection.sentTap = { if $0.type == EventType.confirmReply { reply = try? $0.payload(ConfirmReply.self) } }
        s.confirm(ConfirmRequest(confirmID: "q", cmdID: "c1", summary: cmd.line, countdown: 10))
        #expect(reply == ConfirmReply(confirmID: "q", approved: false))
        s.queue = [cmd]
        s.pump()
        #expect(out?.error == "quit_unconfirmed")
    }

    @MainActor @Test func privateModeWithoutABoundProcessCannotLookUpAnApp() {
        var cfg = SessionConfig()
        cfg.mode = .dryRun
        cfg.captureMode = .app
        cfg.targetApp = "Example"
        cfg.captureEnabled = false
        let s = ClientSession(config: cfg)
        s.simulation.quitTargets = { Issue.record("Unbound private session looked up a target"); return [] }
        var result: ExecOutcome?
        s.events.commandDone = { _, out in result = out }
        s.queue = [WireCommand(cmdID: "c", line: #"quit "Example""#, mode: "dry-run")]
        s.pump()
        #expect(result?.error == "off_target_app")
    }

    @MainActor @Test func pendingQuitCannotReportSuccess() throws {
        let s = session()
        var result: ExecOutcome?
        s.events.commandDone = { _, out in result = out }
        let command = WireCommand(cmdID: "c1", line: #"quit "X""#, mode: "background")
        s.inFlight = command
        var out = ExecOutcome(ok: true, via: "workspace", postedAt: s.clock.now() - 4)
        out.quitCheck = { false }
        s.finish(command, out)
        #expect(result?.ok == false && result?.error == "quit_pending")
    }

    @MainActor @Test func stopCancelsPendingVerification() async throws {
        let s = session()
        let command = WireCommand(cmdID: "c1", line: #"quit "X""#, mode: "background")
        s.inFlight = command
        s.events.commandDone = { _, _ in Issue.record("Unexpected acknowledgement") }
        var out = ExecOutcome(ok: true, via: "workspace", postedAt: s.clock.now())
        out.quitCheck = { false }
        s.finish(command, out)
        #expect(s.inFlight?.cmd_id == command.cmd_id)
        s.halt(nack: nil)
        #expect(s.inFlight == nil)
        try await Task.sleep(for: .milliseconds(120))
    }
}
