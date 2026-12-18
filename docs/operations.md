# Operation, files and recovery

Commands run as the normal desktop user. The Python virtual environment must
include system site packages for native IBus bindings.

| Command | Effect |
| --- | --- |
| `setup` | Interactive workstation configuration; works before config exists. Source users start with `./setup.sh` |
| `setup --check` | Read-only desktop/conflict check; no downloads or activation |
| `setup --advanced` | Individual recorder path, adapter port and realtime URL prompts |
| `test` | Optional human-controlled draft/pause/Stop check, with separately consented microphone measurement |
| `doctor` | Desktop/runtime/version and local gateway key/trust checks if selected; no network/audio |
| `doctor --upstream` | Direct: catalog/health readiness. Gateway: authorized catalog only. Never load a model |
| `install` | Create/update companion unit and separate profile; no activation |
| `enable` | Save previous running profile, start unit and select companion |
| `disable` | Restore previous profile and disable/stop unit |
| `uninstall` | Disable then remove only unchanged owned unit/profile files |
| `uninstall --setup` | Guided cleanup of additional unchanged setup-owned recorder/shortcuts/prerequisites; preserve user data and shared packages |
| `./setup.sh` → Uninstall | Integration cleanup, then independent opt-in removal of the owned Python environment and verified recorder download; run outside that environment |
| `status` | Read recorder profile/state and companion unit state |
| `serve` | Internal service entry point; do not run inside your editor for normal use |
| `restore` | Internal exit-time keyboard recovery; no recording |

## Installed paths

- `~/.config/whisrs-ibus/config.toml`: your settings, preserved on uninstall.
- Your configured gateway key/CA files, when used: operator supplied, never generated or removed by this installer.
- `~/.config/whisrs/profiles/whisrs-ibus.toml`: generated output-suppression profile.
- `~/.config/systemd/user/whisrs-ibus.service`: generated unit using the installation Python.
- `~/.local/state/whisrs-ibus/installation.json`: hashes of owned generated files.
- `~/.local/state/whisrs-ibus/activation.json`: previous recorder profile.
- `~/.local/state/whisrs-ibus/management.lock`: prevents overlapping management commands.
- `~/.local/state/whisrs-ibus/live-test.json`: optional human answers and aggregate counts; no audio/transcript.
- `$XDG_RUNTIME_DIR/whisrs-ibus-previous.json`: previous normal keyboard.
  Custom/probe engine names get separate recovery filenames.

Configuration and state paths respect their XDG overrides. Management state
contains paths/profile names, not API keys or transcripts. The unit/profile
files remain separate from upstream whisrs base configuration.

For files added by the guided bootstrap, optional uinput access and ownership
rules, see [guided setup](setup.md). A never-activated installation can be
removed while its recorder is stopped; an active/used profile still requires
an idle recorder to restore its previous profile safely.

Uninstall reports profile restoration, service shutdown and individual removed
paths. Guided cleanup also names removed shortcuts and retained/modified items,
then lists preserved user-data/software paths without displaying their contents.
For plain `uninstall`, progress goes to stderr and stdout retains its JSON result;
interactive `uninstall --setup` displays its progress in the terminal before
the final result. Removal confirmations and ownership protections still apply.

Installation refuses existing unmanaged destinations or edited managed files.
Back up custom changes before resolving a conflict; do not delete upstream
configuration to bypass the check. Install does not start the service. Enable
refuses an occupied adapter port and does not silently stop another adapter.
A custom recorder launcher that forces a different profile can prevent enable;
this is detected and rollback attempted rather than assuming success.

Profile changes in whisrs 0.2.4 are asynchronous: the command acknowledges a
request before the daemon finishes restarting. Activation/deactivation now
waits up to 10 seconds per transition for an idle running daemon and matching
running/selected profiles. A temporarily missing socket or an old profile is
not treated as immediate failure. Profile requests refused during an earlier
restart are rechecked/retried while idle, at most once per second.

Rollback is also verified against actual state. The previous-profile record is
removed only after restoration and adapter shutdown both succeed. An
incomplete rollback reports that explicitly and keeps the record for recovery.
No recording is started or cancelled by these management commands.

## Read-only diagnostics

```bash
systemctl --user status whisrs-ibus.service
systemctl --user show whisrs-ibus.service -p MemoryCurrent -p MemoryMax -p MemorySwapMax
journalctl --user -u whisrs-ibus.service -n 25 --no-pager
whisrs status
whisrs profile
```

Adapter logs contain lifecycle reasons/counts, not audio or transcripts. Your
selected route, protocol and configured pause threshold appear in the local
health response. Recognition logs include event counts and aggregate PCM
level/minimum/maximum/quiet-duration metadata, never the samples themselves.
These help distinguish a silent microphone or noisy room from transport errors.
Gateway keys, certificate content and transcripts are not logged. Your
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
The legacy enhancement's `engineering-speech` input-method name is also
recognized during migration, so it cannot be saved as the normal keyboard if
IBus selects it as a fallback after another speech engine exits.
The service has restart-on-failure; a draft may be lost after a crash, but
already committed text remains in the document.

If enable/disable reports an incomplete rollback, inspect `whisrs profile` and
`activation.json`, select your known previous profile explicitly while idle,
and stop the companion unit. Do not select a guessed keyboard layout. If a
normal keyboard is not restored, use GNOME's input-source selector to choose
your usual installed keyboard and inspect the journal before retrying.

An early 0.2.0 candidate at commit `d52b152` checked the profile immediately and
could trigger rollback during a legitimate restart. If that older version left
the recorder on `whisrs-ibus` with the adapter stopped and no saved activation
record, update the package, then select your **known previous profile** using
`whisrs profile <previous-name>`. Wait for `whisrs status` to report idle and
verify the profile before enabling again. Do not guess the preceding profile
or delete ownership/recovery files to bypass the check.

The source release can be reinstalled from a previous tag, using the same
virtual environment only after disabling the current installation. The source
bootstrap separately offers removal of the dedicated Python environment after
integration cleanup. It refuses to delete a directory from which setup is
executing or which still has service/launcher/process references. Installed
`uninstall --setup` keeps the environment and points to the external source
script. Configuration, credentials, backups and shared packages remain.

## Deployments managed by another project

If another launcher forces a profile at every recorder restart, use that
project's deployment mechanism rather than stacking a second recorder manager
on top. The companion detects a forced profile override and attempts rollback.
Only one service should own the adapter listening port and speech input method.
A deployment can use `serve`/`restore` directly with its own unit and choose the
correct whisrs profile itself; it need not call this project's `enable` command.
Pin a reviewed version and archive checksum rather than following a moving
branch. Installation does not fetch or update a deployment's SSH settings.

## Switching between direct and gateway routes

The guided installer can edit just Connection/model while preserving microphone
calibration and unrelated settings. It pauses a verified owned active adapter
only after Apply, then offers reactivation. Custom realtime URLs remain in
`--advanced`. For manual configuration changes, use the sequence below.

Finish recording, disable the companion with its current config, then edit or
replace the config, run `doctor --upstream`, reinstall the unit/profile and
enable again. Keep engine identity and the old config intact until shutdown
has restored the keyboard. Use the same sequence to return to the direct
example. Gateway mode requires separate authorization/trust and a preloaded
backend; see [configuration](configuration.md) and [LiteLLM](litellm.md).

Route changes are explicit. A broken gateway does not trigger a replay to the
direct server or a cloud provider. Disable/rollback restores the recorder
profile, not external network services or gateway policies.
