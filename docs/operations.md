# Operation, files and recovery

Commands run as the normal desktop user. The Python virtual environment must
include system site packages for native IBus bindings.

| Command | Effect |
| --- | --- |
| `doctor` | Desktop, native runtime and tested whisrs version; no network/audio |
| `doctor --upstream` | Also read server catalog/health; never load a model |
| `install` | Create/update companion unit and separate profile; no activation |
| `enable` | Save previous running profile, start unit and select companion |
| `disable` | Restore previous profile and disable/stop unit |
| `uninstall` | Disable then remove only unchanged owned unit/profile files |
| `status` | Read recorder profile/state and companion unit state |
| `serve` | Internal service entry point; do not run inside your editor for normal use |
| `restore` | Internal exit-time keyboard recovery; no recording |

## Installed paths

- `~/.config/whisrs-ibus/config.toml`: your settings, preserved on uninstall.
- `~/.config/whisrs/profiles/whisrs-ibus.toml`: generated output-suppression profile.
- `~/.config/systemd/user/whisrs-ibus.service`: generated unit using the installation Python.
- `~/.local/state/whisrs-ibus/installation.json`: hashes of owned generated files.
- `~/.local/state/whisrs-ibus/activation.json`: previous recorder profile.
- `~/.local/state/whisrs-ibus/management.lock`: prevents overlapping management commands.
- `$XDG_RUNTIME_DIR/whisrs-ibus-previous.json`: previous normal keyboard.
  Custom/probe engine names get separate recovery filenames.

Configuration and state paths respect their XDG overrides. Management state
contains paths/profile names, not API keys or transcripts. The unit/profile
files remain separate from upstream whisrs base configuration.

Installation refuses existing unmanaged destinations or edited managed files.
Back up custom changes before resolving a conflict; do not delete upstream
configuration to bypass the check. Install does not start the service. Enable
refuses an occupied adapter port and does not silently stop another adapter.
A custom recorder launcher that forces a different profile can prevent enable;
this is detected and rollback attempted rather than assuming success.

## Read-only diagnostics

```bash
systemctl --user status whisrs-ibus.service
systemctl --user show whisrs-ibus.service -p MemoryCurrent -p MemoryMax -p MemorySwapMax
journalctl --user -u whisrs-ibus.service -n 25 --no-pager
whisrs status
whisrs profile
```

Adapter logs contain lifecycle reasons/counts, not audio or transcripts. Your
upstream recorder can retain recovery audio after failure; review whisrs's own
history/recovery settings. The companion profile disables normal transcript
history and sends empty acknowledgements so the recorder does not duplicate
IBus text output.

## Failure recovery

Ordinary typing, a field change or cancellation stops insertion. A normal Stop
retains pending recognition across an input reset; the final result is still
required. The final-result wait is bounded at 30 seconds. Same-field mouse/caret
changes are not universally detectable: keep the field/cursor stationary.

On service exit, systemd invokes `restore` with the same configuration. It
restores a saved real keyboard when a temporary speech engine remains selected.
The service has restart-on-failure; a draft may be lost after a crash, but
already committed text remains in the document.

If enable/disable reports an incomplete rollback, inspect `whisrs profile` and
`activation.json`, select your known previous profile explicitly while idle,
and stop the companion unit. Do not select a guessed keyboard layout. If a
normal keyboard is not restored, use GNOME's input-source selector to choose
your usual installed keyboard and inspect the journal before retrying.

The source release can be reinstalled from a previous tag, using the same
virtual environment only after disabling the current installation. The public
installer does not remove a Python environment from which it is executing.

## Deployments managed by another project

If another launcher forces a profile at every recorder restart, use that
project's deployment mechanism rather than stacking a second recorder manager
on top. The companion detects a forced profile override and attempts rollback.
Only one service should own the adapter listening port and speech input method.
A deployment can use `serve`/`restore` directly with its own unit and choose the
correct whisrs profile itself; it need not call this project's `enable` command.
Pin a reviewed version and archive checksum rather than following a moving
branch. Installation does not fetch or update a deployment's SSH settings.
