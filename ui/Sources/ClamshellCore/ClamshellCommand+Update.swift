import Foundation

/// Update and install calls on the CLI.
///
/// Split from `ClamshellCommand` for the file-length rule: these are the only
/// calls that reach the network or ask for an administrator password, so they
/// need their own long timeouts and read better apart from the session wiring.
public extension ClamshellCommand {
    /// Wait allowed for an update check: the CLI bounds the network call itself,
    /// so this only has to be longer than that bound.
    private static let networkTimeout: TimeInterval = 180

    /// Wait allowed for install and uninstall: they download a package and keep
    /// an administrator password dialog open for as long as the user needs.
    private static let longTimeout: TimeInterval = 900

    /// Check for a newer release without installing anything.
    ///
    /// The CLI throttles the request to once a day unless `force` is set, so a
    /// periodic call is cheap. A failed check is not an error: the decoded
    /// status carries the reason and the rest of the app keeps working.
    ///
    /// The network call itself is bounded to 60 seconds inside the CLI, so this
    /// wait is deliberately longer than the default: a slow but working check
    /// must not be reported as a failure.
    ///
    /// - Parameter force: Bypass the throttle and query the network now.
    /// - Returns: The decoded update status.
    /// - Throws: `ClamshellError` when the CLI is missing or returns unusable output.
    func updateStatus(force: Bool = false) throws -> UpdateStatus {
        var arguments = ["update", "--json"]
        if force {
            arguments.append("--force")
        }
        let output = try run(arguments, timeout: Self.networkTimeout)
        guard let data = output.data(using: .utf8) else {
            throw ClamshellError.commandFailed(command: "update", detail: "unreadable output")
        }
        return try JSONDecoder().decode(UpdateStatus.self, from: data)
    }

    /// Install the release the last check found.
    ///
    /// The CLI downloads the installer, verifies its checksum and asks for one
    /// administrator approval. This is the only call that changes the system, so
    /// the app only makes it after an explicit user confirmation. It is also the
    /// longest call the app makes: the download and the password dialog are both
    /// open-ended, so it must not inherit the short default timeout.
    ///
    /// - Parameter expectedVersion: The version the user consented to. The CLI
    ///   refuses to install anything else, so a release published between the
    ///   check and the click cannot be installed by surprise.
    /// - Returns: The textual confirmation printed by the CLI.
    /// - Throws: `ClamshellError` when the download, verification or install fails.
    func installUpdate(expectedVersion: String? = nil) throws -> String {
        try run(
            ClamshellCommand.installArguments(expectedVersion: expectedVersion),
            timeout: Self.longTimeout
        )
    }

    /// Build the `clamshell update --install` argument list.
    ///
    /// Kept separate from `installUpdate` so the pinning of the consented version
    /// is unit-testable without spawning the CLI.
    ///
    /// - Parameter expectedVersion: The version the user consented to, or `nil`.
    /// - Returns: The arguments to pass to the CLI.
    static func installArguments(expectedVersion: String?) -> [String] {
        var arguments = ["update", "--install"]
        if let expectedVersion {
            arguments.append(contentsOf: ["--expect-version", expectedVersion])
        }
        return arguments
    }

    /// Remove the helper, sudoers rule, launcher and installed sources.
    ///
    /// This is the one destructive call the app makes, so it only runs after an
    /// explicit confirmation. It needs one administrator approval, which the CLI
    /// raises itself through its own GUI prompt, so it uses the long timeout: the
    /// dialog stays open until the user answers it.
    ///
    /// - Returns: The textual confirmation printed by the CLI.
    /// - Throws: `ClamshellError` when the CLI is missing or the removal fails.
    func uninstall() throws -> String {
        try run(["uninstall"], timeout: Self.longTimeout)
    }
}
