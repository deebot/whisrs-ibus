# Changelog

## Unreleased

- Expand the component diagram with generic workstation/server boundaries,
  configurable ports, optional SSH and local routes, and draft/final callbacks.

- Fix Mermaid sequence-message separators and provide committed PNG/SVG diagrams.
- Add local, checksum-pinned diagram generation with an existing sandboxed browser.

## 0.1.0 — experimental preview

- Extract the native IBus composition adapter into a standalone Python package.
- Display replacement provisional transcripts and commit final phrases once.
- Preserve pending recognition during normal Stop/reset handling.
- Restore the previous keyboard after completion, cancellation or service exit.
- Configure local API URLs, model, recorder path, port and optional model loading.
- Add separate per-user systemd service with a 256 MiB cap and no swap.
- Add reversible profile activation, ownership checks and rollback on failure.
- Include pure tests, bounded synthetic desktop checks and a read-only doctor.

This preview targets Ubuntu GNOME Wayland with whisrs 0.2.4 and Lemonade.
Desktop acceptance on other applications/distributions remains unverified.
