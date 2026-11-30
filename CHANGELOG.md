# Changelog

All notable changes to this project are documented here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

While the major version is `0`, the interface may still change between minor
releases, and breaking changes are noted explicitly.

## [Unreleased]

## [0.6.2] - 2026-11-30

### Fixed

- **Installed copies now carry a version marker.** The package and the
  user-level source sync never wrote a `VERSION` file, so `diagnose` reported
  `support None; lib None` and its version-skew check silently degraded to
  unknown. Both now record the marker, and `diagnose` compares real numbers.

## [0.6.1] - 2026-11-30

### Fixed

- **The package stages every module the CLI imports.** The 0.6.0 payload was
  built from a hand-written file list and missed `clamshell_sleep`,
  `clamshell_diagnostics` and `clamshell_probe_parse`, so the self-updated CLI
  died on import until the files were restored by hand. The staging is now a
  glob, the release workflow imports the entry point from the staged tree
  before publishing, and a test keeps the payload and the import graph in sync.

## [0.6.0] - 2026-11-30

### Added

- **`clamshell diagnose`.** A read-only, unprivileged snapshot that answers why
  this Mac will or will not sleep: the `SleepDisabled` flag, who holds power
  assertions, lid and external-display state, whether the watcher process is
  actually alive, the session state, log tails, and whether the menu bar app and
  the terminal exec the same installed copy (or a version-skewed one). Ends with
  a one-line verdict; `--json` gives the same facts as data.
- **Sleep after a shut lid.** A session that ends while the lid is closed used to
  leave the Mac running: the restore is not a lid event, so macOS never re-evaluated
  it. After a confirmed restore — lid shut and no external display — the CLI and the
  watcher now run `pmset sleepnow`. Skip it with `clamshell off --no-sleep` or
  `SLEEP_NOW=0` in the watcher environment; unreadable probes never force sleep.

### Fixed

- **A restore is trusted only when the flag actually clears.** The watcher and
  `reconcile` treated any helper exit code as success, so a `SleepDisabled` that
  survived the call silently left the machine unable to sleep. The flag is now
  re-read after the call, and a lingering one retries within the same attempt
  budget and notifies on final failure.
- **A dead watcher is no longer trusted.** Liveness was a substring match on
  `launchctl list`, which also matched leftover entries with no process; a crashed
  watcher was skipped by `reconcile` instead of re-armed. The parsed PID decides
  now, and the last exit status is reported.

- **The session-end notification now actually arrives.** It was posted after
  `launchctl remove`, which signals the watcher itself, so the last line almost
  never ran. It is posted before the job removes itself, and a backslash in the
  text is escaped instead of breaking the AppleScript string.
- **Installing from the menu bar no longer gets killed after 30 seconds.** The
  app's short default timeout covered a download and an open administrator
  password dialog; install and uninstall now allow 15 minutes, and a slow update
  check is no longer reported as a failure.
- **A slow download is no longer cut off at 60 seconds.** The transfer is bounded
  by `curl --max-time` alone instead of also inheriting the CLI's default
  subprocess timeout.
- **Uninstalling can no longer leave a Mac that cannot sleep.** The privileged
  step runs first and stops before deleting anything if sleep is still disabled;
  the watcher and state are cleared only after it succeeds, and the login item is
  dropped only after the removal worked.
- **An update installs the version the user agreed to.** `--expect-version` pins
  the consented release, the check is always fresh for an install, and a failed
  check refuses to fall back to a cached release.
- **Archive names are validated before they reach root.** The installer name must
  be a bare `Clamshell-<version>.pkg`; the path is shell-quoted, the download is
  pinned to https on GitHub, the size is checked against the API, and the sha256
  is re-verified as root immediately before installing.
- **A failed post-install step no longer reports the whole update as failed.** The
  package is installed by then, so the result carries a partial-success detail
  instead of an exception that hides the completed install.
- `schedule_auto_off` no longer clears the session state before the replacement
  watcher is registered, so a failed `launchctl submit` cannot strand a session.
- The update cache is written atomically, and a cache with a non-numeric
  `checkedAt` no longer breaks a check that promises not to raise.
- Draft releases are ignored, and a release with several packages prefers the
  canonical `Clamshell-<version>.pkg` instead of the first one listed.
- The package postinstall creates the helper log only when it is missing, so an
  upgrade no longer erases the history of an earlier failed restore.
- The release workflow only publishes a tag that is on `main`, and verifies the
  published asset digest after upload.

## [0.5.0] - 2026-10-30

### Added

- **End-of-session notifications.** The watcher posts a notification when a
  session ends and names the reason (the timer finished, or the battery reached
  the floor), and warns when a restore fails for good so the machine is not left
  awake unnoticed. Set `NOTIFY=0` in the environment to keep the watcher silent.
- **Launch at Login.** The menu bar app can register itself as a login item
  through `SMAppService`, so a reboot no longer leaves a session unmanaged. The
  row appears only for the installed bundle, and a registration macOS is still
  holding for approval is explained instead of silently showing as off.
- **Uninstall from the menu.** An **Uninstall Clamshell…** row removes the
  helper, the sudoers rule and the command line behind one confirmation, and
  drops the login item first so it cannot relaunch an app whose CLI is gone.

### Changed

- `package.sh` implements the `--unsigned` flag it always documented, rejects an
  unknown argument instead of ignoring it, and signs the product package with a
  Developer ID Installer certificate when one is present.
- A version tag now builds and publishes the installer from CI
  (`.github/workflows/release.yml`), so the released package is built from the
  tagged commit and the tag is checked against the version in the sources.

## [0.4.0] - 2026-10-30

### Added

- `clamshell update` checks GitHub Releases for a newer version, and
  `clamshell update --install` downloads, verifies and installs it. The check is
  throttled to once a day (`--force` overrides), and the result is available as
  JSON with `--json` for the menu bar app.
- The menu bar app checks for updates in the background and offers **Update
  to X.Y.Z…** when one is available, next to an always-present **Check for
  Updates…** row. Installing always asks for confirmation first, and the app
  offers to restart once the new version is in place.
- The installer is verified against the release's `sha256` digest before it is
  installed. A release without a digest is refused unless
  `--allow-unverified` is passed, so the default path never installs unverified
  code. `--dry-run` downloads and verifies without installing.
- An active keep-awake session is re-armed on the new version after an upgrade,
  so the new watcher takes over without restoring sleep. The updated sources are
  also copied into the user-owned support directory, which the menu bar app reads.

### Changed

- Release selection prefers a final release over a pre-release and only ever
  offers something strictly newer than the running version. With this project's
  releases currently all marked as pre-releases, the newest pre-release is
  offered instead, so updates still work either way.

## [0.3.0] - 2026-10-28

### Added

- `clamshell reconcile` re-aligns a pending session after a restart: a trigger
  still in the future is re-armed with the remaining time, and one that already
  passed restores sleep instead of leaving it disabled forever. The menu bar app
  runs it at launch.
- `clamshell status --json` and `clamshell battery --json` emit machine-readable
  state. The menu bar app now reads the JSON form, falling back to the text
  parser for an older CLI.
- `clamshell darken` blanks the display on demand, so the menu bar toggle also
  applies to a session that is already running.
- The menu bar app remembers the chosen battery floor, duration, custom span and
  display toggle across launches.
- `clamshell on` now always starts the session watcher, including for an
  unlimited session with no time limit and no battery floor. The watcher is what
  keeps the built-in panel dark for a shut lid, and an unlimited session is
  re-armed by `clamshell reconcile` after a restart.

### Fixed

- The built-in display is now blanked when the lid closes. With sleep disabled
  macOS does not do this on its own: the idle display timer normally handles it,
  and on battery that timer is off, so a shut lid could leave the panel lit. The
  session watcher blanks it again on every pass, and skips that when an external
  display is attached or any probe fails.
- `clamshell off` restores sleep before cancelling the timer. Cancelling first
  could leave sleep disabled with no trigger and no state file to recover from.
- The watcher no longer discards a failed restore: it retries, logs to
  `~/Library/Logs/clamshell.log`, and keeps the state file so a refused `sudo`
  cannot let the battery drain unnoticed.
- A duration longer than 30 days is rejected by the CLI, matching the limit the
  menu bar app already enforced, so a stray digit cannot schedule a session years
  out.
- The menu bar no longer crashes with `NSInternalInconsistencyException` when the
  status menu is rebuilt while it is still installed — for example after picking a
  custom battery floor. The state row is created per build, like every other item.
- The menu now checks the duration that is actually running, and nothing is
  checked when a custom span is in use.
- A command that times out keeps the child's stderr in the error message, so a
  Python traceback is no longer replaced by a bare "timed out". The text is
  truncated, so a runaway log cannot bloat the alert.
- The helper keeps logging when a rotation step fails: under `set -e` a failing
  `chmod`/`mv` could abort it before the current action was recorded.
- The version test now compares both `Info.plist` keys through `plistlib`, so a
  bundle whose two version strings drifted apart is caught instead of passing on
  a substring match.
- `ui/build.sh` names the real problem when an earlier `sudo` install left a
  root-owned bundle behind, instead of failing with a bare permission error, and
  no longer hides `swiftformat` output.
- The menu bar app no longer hangs for the full command timeout when the CLI
  writes more than the ~64 KiB pipe buffer. Output is drained on background
  queues, and a timed-out child is terminated, then killed if it refuses to exit.
- A CLI error is now shown in front of the active app, and the countdown keeps
  ticking while the menu is open.
- `clamshell status` reports a reached battery floor even when a time limit is
  also active.
- The helper rotates its log through a `mktemp` file, so a pre-created symlink at
  the old predictable path cannot redirect the write. The rotated file keeps the
  world-readable `644` mode of the original.
- A command that times out now returns even when a surviving descendant still
  holds the output pipe open, so the app can never wait forever on a reader.
- `package.sh` fails with a clear message when the version cannot be read and
  ships only the known modules instead of every `clamshell_*.py`.

### Documentation

- README states the current version, documents the helper log and state-file
  paths, and no longer implies the helper copy under
  `~/Library/Application Support/clamshell/` is what runs as root.

## [0.2.0] - 2026-10-18

### Added

- Manual entry in the menu bar app: **Custom…** under the duration choices
  accepts forms like `45m`, `2h`, `1h30m` or a bare number of minutes, and
  **Custom…** under the battery floor accepts any level from 5% to 95%.

### Changed

- The battery floor is now a value rather than a fixed set, so a hand-entered
  level becomes a first-class choice and is shown as a checked menu row.

## [0.1.1] - 2026-10-18

### Fixed

- The menu bar app no longer prevents the Mac from sleeping. It opted out of
  App Nap with `.userInitiated`, which also sets the `idleSystemSleepDisabled`
  bit, so the app held a power assertion for as long as it ran. After a timed
  session expired the Mac stayed awake instead of sleeping. The policy now uses
  `.userInitiatedAllowingIdleSystemSleep` and is covered by tests.

## [0.1.0] - 2026-10-17

First pre-release. The core behaviour is usable, but the command interface is
not yet frozen.

### Added

- `clamshell on` to keep the Mac awake with the lid closed, plus `off` and
  `status`.
- `--for SPAN` on `on` to restore sleep after a duration such as `45m` or
  `1h30m`.
- `--battery PERCENT` on `on` to restore sleep at a battery floor, applied only
  while running unplugged.
- `--darken` on `on` to blank the display immediately with `pmset
  displaysleepnow`, for setups where closing the lid leaves the panel lit.
- `clamshell battery` to show the level, power source and configured floor.
- `install` and `uninstall` commands that set up a root-owned helper with a
  narrow `NOPASSWD` sudoers rule behind a single admin prompt.
- A launchd watcher that restores sleep on the deadline or the battery floor.
- A Swift menu bar app with a live countdown, battery floor selection, a
  display toggle and surfaced CLI errors.
- `--version`, and bundle/version consistency checks.

[Unreleased]: https://github.com/Bagilov/clamshell/compare/v0.6.2...HEAD
[0.6.2]: https://github.com/Bagilov/clamshell/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/Bagilov/clamshell/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/Bagilov/clamshell/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Bagilov/clamshell/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Bagilov/clamshell/compare/v0.3.0...v0.4.0
[0.3.0]: https://github.com/Bagilov/clamshell/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Bagilov/clamshell/compare/v0.1.1...v0.2.0
[0.1.1]: https://github.com/Bagilov/clamshell/compare/v0.1.0...v0.1.1
[0.1.0]: https://github.com/Bagilov/clamshell/releases/tag/v0.1.0
