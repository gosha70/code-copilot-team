# Changelog

A fixture for tests/test-release-map.sh: release 9.9.0 of a CHANGELOG, in the
shape the real one has.

## [Unreleased]

### Added

- **Something unreleased.** Not part of 9.9.0.

## [9.9.0]

The fixture release: ships & sails, a "quoted" word, and
<script>alert("changelog")</script> that must arrive as text. See
`docs/releasing.md` and #101.

### Highlights

- **Sails & "masts" <script>.** The first highlight, with `code #7` and a
  link to [the release steps](docs/releasing.md) (#101).
- **A second highlight.** It names #102 and continues on an indented line.

### Upgrade notes

Read these before you upgrade from 9.8.0.

- **Refresh the install:** `./scripts/setup.sh --sync --claude-code`, then
  start a new session (#103).
- **Recreate the store.** Nothing is migrated.

### Added

- **One.** An added entry.
- **Two.** An added entry with a nested list:
  - a nested item, which is not an entry of its own
- **Three.** An added entry.

### Changed

- **Changed one.** A changed entry.

### Fixed

- **Fixed one.** A fixed entry.
- **Fixed two.** A fixed entry.

### Security

- **Security one.** A security entry.

## [9.8.0]

### Added

- **Old.** Not part of 9.9.0.
