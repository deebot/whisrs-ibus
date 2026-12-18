# Changelog

## Unreleased

### 0.2.0 development candidate

- Offer separate optional removal of the dedicated Python environment and pinned recorder download from the external source uninstaller, both default Keep after service cleanup. Verify ownership and recorder hashes; preserve in-use, referenced, customized, mounted or symlinked directories and all configuration/credentials/backups. Installed uninstallers keep their running environment.
- Print uninstall progress for profile restoration, service shutdown, removed files/shortcuts/launcher, already-absent files and retained customizations or optional prerequisites. List kept user-data paths without contents; retain plain uninstall's JSON stdout by sending its progress to stderr.
- Offer Install/update, Uninstall, Check and Exit before dependency or Python-environment updates; run cleanup from the source checkout without reinstalling the package. Keep cleanup confirmation, user-data preservation and busy-recorder protection.
- Replace the default prompt chain with staged onboarding and existing-installation tasks; derive connection URLs, show source revision, support Back and targeted edits, and retain advanced settings.
- Preserve existing microphone VAD calibration; explicitly reset it with `server`, and apply requested recorder microphone edits with private backups while preserving other TOML settings.
- Recognize actual GNOME custom Stop/Cancel bindings during composition. Keep a usable pair even when a conflicting leftover shortcut also exists.
- Support approved updates of an idle owned active adapter with previous-file/activation rollback; keep unknown, modified, competing or busy deployments blocked.
- Add optional `test` acceptance for draft, pause-finalization and Stop, plus separately consented in-memory microphone measurement and review-before-save VAD suggestions. Record only human answers and aggregate counts.
- Remove the ineffective language prompt; document that the current speech session is server-controlled.
- Display existing GNOME dictation bindings and offer Keep, Suggested, Custom or terminal controls. Default to keeping a usable pair, otherwise suggested keys; preserve recorder TOML and external shortcut ownership.
- Use Super+Shift+D for standard Cancel to avoid GNOME's input-capture shortcut. Check conflicts immediately and return to shortcut selection without losing server/model answers, including conflicts detected during final plan review.
- Validate connection inputs before applying configuration; add explicit required examples, Retry/Change/Cancel recovery, direct catalog model selection and audio-free WebSocket checks. Keep Lemonade-specific probes separate and report gateway backend readiness as unverified.
- Show the configuration file and referenced file paths before asking to reuse them, without displaying configuration values or file contents.
- Offer standard keys, validated custom keys, or unchanged existing shortcuts/terminal controls; check known GNOME built-in conflicts and show the selected controls in the plan and completion messages.
- Clarify Yes/No defaults as `[y/N]` or `[Y/n]`, explain configuration reuse, and show standard or custom shortcuts before registration.
- Add `./setup.sh`, an interactive Ubuntu GNOME Wayland bootstrap and `setup --check` preflight, with verified minimal-recorder provisioning and explicit direct/gateway settings.
- Offer namespaced/reused GNOME shortcuts, narrowly scoped uinput prerequisites and `uninstall --setup` ownership-aware cleanup; preserve existing managed setups, secrets and user edits.
- Make companion file installation transactional and allow cleanup of a never-activated installation with a stopped recorder.
- Wait for asynchronous recorder restarts during enable/disable and rollback; verify both running and selected profiles, and retain recovery state if restoration fails.
- Add optional LiteLLM-to-Lemonade speech transport, preserving direct mode and old configurations as defaults.
- Separate authenticated gateway alias selection from the actual backend model ID and snapshot recognition semantics.
- Read dedicated keys from protected files, verify TLS/CA trust and refuse redirects; never replay audio to another route.
- Preserve flat Lemonade pause settings with the realtime compatibility header and optional microphone VAD calibration.
- Add an offline, checksum-guarded operator overlay for the reviewed LiteLLM 1.113.4 session-model policy.
- Preserve pending finals when a toolkit resets just before Stop dispatch, and recognize XKB shortcut modifiers.
- Recognize the legacy enhancement's speech engine during keyboard recovery, including coexisting test-probe cleanup.
- Stop the recorder on unexpected upstream closure; expose metadata-only event/level diagnostics.
- Add gateway doctor/config examples, wire/policy regression tests and direct/gateway desktop fixtures.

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
