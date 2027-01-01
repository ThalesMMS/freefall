import AppKit
import FreefallCore

/// A wire flag or an automatic answer alone cannot authorize a quit.
/// The panel must have shown the same line with the same command id.
struct QuitApproval {
    var pending: ConfirmRequest?
    private var approved: ConfirmRequest?

    mutating func answered(id: String, approved yes: Bool) {
        approved = yes && pending?.confirm_id == id ? pending : nil
        pending = nil
    }

    mutating func consume(_ cmd: WireCommand) -> Bool {
        defer { approved = nil }
        return cmd.confirmed == true && approved?.cmd_id == cmd.cmd_id && approved?.summary == cmd.line
    }
}

/// Keep the original application instance through verification, even if
/// another process starts with the same name or reuses the PID.
struct QuitTarget {
    let pid: pid_t
    let matches: (String) -> Bool
    let request: () -> Bool
    let exited: @Sendable () -> Bool

    static func running() -> [QuitTarget] {
        NSWorkspace.shared.runningApplications.compactMap { app in
            guard app.activationPolicy == .regular, !app.isTerminated else { return nil }
            return QuitTarget(pid: app.processIdentifier, matches: { query in
                app.localizedName?.caseInsensitiveCompare(query) == .orderedSame ||
                    app.bundleIdentifier?.caseInsensitiveCompare(query) == .orderedSame ||
                    app.bundleURL.map { ApplicationNames.matches(query, url: $0) } == true
            }, request: { app.terminate() }, exited: { app.isTerminated })
        }
    }
}
