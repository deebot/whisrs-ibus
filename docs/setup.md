# Guided workstation installer

From a downloaded source checkout, run in a **normal desktop terminal**:

```bash
./setup.sh
```

No virtual environment activation is needed first. Run without sudo; the
installer requests sudo in your terminal only for selected Ubuntu prerequisites
and optional virtual-keyboard access. No password is stored by this project.

For inspection only:

```bash
./setup.sh --check
```

This reports desktop prerequisites and conflicting services without downloads,
configuration changes, recording or text insertion. Exit 0 means setup can
proceed; exit 1 means a listed prerequisite/conflict needs attention. This is
readiness for the installer, not a recognizer/model health check.

If the package is already installed in a suitable environment:

```bash
whisrs-ibus setup
whisrs-ibus setup --check
```

The source bootstrap additionally creates the Python environment. The installed
`setup` command configures the application in the environment from which it runs.
That environment must expose Ubuntu's system IBus/PyGObject bindings.

## Scope and things to have ready

The installer targets **Ubuntu 24.04/26.04 x86_64, GNOME, Wayland and Python
3.11+** with a running local user D-Bus/systemd session. The live preflight was
checked on Ubuntu 24.04; a fresh Ubuntu 26.04 desktop has not had acceptance
testing. Other distributions/desktops should use the manual instructions.

You supply a working Lemonade speech server and an already-downloaded model.
Choose one connection:

| Route | What you supply |
| --- | --- |
| Direct | Lemonade HTTP and WebSocket origins on workstation loopback, either a local server or an already-established SSH tunnel |
| Gateway | LiteLLM WSS endpoint, authorized speech alias, actual Lemonade model ID, dedicated speech key, and CA certificate if system trust is insufficient |

Only Lemonade's replacement-snapshot realtime protocol is supported. A gateway
does not make arbitrary cloud speech APIs compatible. The gateway must already
have the required model-binding policy; see [LiteLLM setup](litellm.md).

**Load the selected Whisper model in Lemonade before recording.** In gateway
mode a successful authorized catalog check does not prove that the recognizer
is loaded. The installer cannot load it through the restricted LiteLLM API.
Direct mode optionally allows loading an already-downloaded model at recording
start. Neither mode downloads weights or falls back to another provider.

The installer does not provision Lemonade/LiteLLM, create SSH accounts/tunnels,
change BIOS/GPU/NPU settings, change login sessions, repair Ubuntu kernels or
install/migrate VS Code. Application input-method requirements still apply;
see [compatibility](compatibility.md).

## Installation flow

![Guided bootstrap, connection configuration, ownership and optional activation](diagrams/setup.png)

[Zoomable SVG](diagrams/setup.svg) · [Mermaid source](diagrams/setup.mmd)

1. **Check the desktop.** Refuse root, unsupported sessions, an active companion,
   known active legacy adapters or a profile-forcing managed recorder launcher.
   The installer explains these conflicts; it does not stop or replace them.
2. **Prepare Ubuntu dependencies if needed.** Show missing packages and ask
   before running apt. An interrupted package state blocks apt changes with
   instructions to resolve it yourself. Drivers/kernels are not repaired.
3. **Create the managed Python environment.** Use
   `~/.local/share/whisrs-ibus/venv` with `--system-site-packages`, then install
   this source. Existing unmarked environments are preserved. An optional
   command launcher is created at `~/.local/bin/whisrs-ibus` only if that path
   is free. An existing command is never overwritten.
4. **Select the upstream recorder.** Reuse supported whisrs 0.2.4 and its sibling
   daemon, or choose `download`. Download obtains the pinned minimal release
   (about 19 MB) over HTTPS and verifies its SHA-256 before execution. Only
   `whisrs`, `whisrsd`, `LICENSE` and `README.md` are extracted; upstream install
   scripts/sidecars are not run. No model is downloaded.
5. **Configure the connection.** Ask direct/gateway, endpoint, model, optional
   calibrated VAD threshold, port and shortcut preference. Reuse an existing
   config or explicitly replace it after an owner-only backup. Gateway keys
   come from an owner-only regular file or hidden input, never a command-line
   argument. A custom CA must parse successfully with certificate verification
   enabled.
6. **Review and apply the workstation plan.** Create the companion config and
   profile/unit. Preserve an existing recorder config. Create a plain upstream
   recorder unit only if none exists, or update an unchanged setup-owned unit.
   Existing unrelated services and profile-forcing launchers are not adopted.
7. **Prepare virtual-keyboard access if required.** With a separate sudo step,
   create only the two fixed files listed below. Use logind's active local
   session ACL via `uaccess`; no `input` group membership or world-writable
   permissions are added. Sometimes a logout/login is required before continuing;
   the installer reports that rather than logging you out.
8. **Run read-only checks and offer activation.** Start an idle recorder only
   when activation is chosen. Wait for its control socket, then use the verified
   profile-switch logic to enable the adapter. No microphone is started. If
   checks fail, the installed files remain available for diagnosis/retry.

The guided environment is outside the clone, so removing the downloaded source
after successful setup does not remove that environment. Keep the environment
itself until its services are disabled/uninstalled. If `~/.local/bin` is not
in the current shell's PATH, use the full command path shown at completion.

## Prompts and defaults

- The direct route is the default; the gateway route is explicit.
- The default adapter port is 13308. A conflicting listener is refused.
- The suggested model is `whisper-v3-turbo-FLM`; enter the actual installed
  speech model, not an LLM/chat model.
- The direct default origin is `http://127.0.0.1:13306`, assuming an existing
  tunnel. For local Lemonade on another port, enter its real origin/WS URL.
- The suggested gateway alias is `local/whisper-live`. The alias selects the
  gateway deployment; the actual model ID selects its Lemonade recognizer.
- VAD calibration is blank by default. `0.03` helped one microphone, but raising
  the gate can miss quiet speech. See [configuration](configuration.md).
- New recorder configs use microphone `default` and language `en`, both offered
  as editable prompts. Existing recorder configs are preserved.
- Shortcut registration defaults to Yes; activation defaults to No.

The standard shortcuts are Super+Shift+W (start/Stop) and Super+Shift+Escape
(Cancel). Existing identical controller/action bindings can be reused. Other
GNOME custom bindings with those keys cause a conflict rather than being
overwritten. Rerun with shortcut registration declined, or free the binding
manually. GNOME extensions/other global shortcut managers may need their own
conflict review. Existing upstream `[hotkeys]` settings also block adding GNOME
bindings until that potential duplicate is resolved or registration is declined.
The installer does not register upstream raw keyboard readers.

## Files and ownership

XDG configuration/data/state overrides are respected. These are default paths:
The terminal and user systemd manager must agree on those paths; a shell-only
override is reported as a prerequisite conflict rather than silently writing
units/configuration the desktop will not find.

| Path | Purpose and cleanup behavior |
| --- | --- |
| `~/.local/share/whisrs-ibus/venv/` | Marked application environment with native system bindings; kept on uninstall |
| `~/.local/share/whisrs-ibus/upstream/0.2.4/` | Optional verified recorder, licence/readme and hash record; kept for reuse |
| `~/.local/bin/whisrs-ibus` | Optional owned launcher symlink; removed only if unchanged |
| `~/.config/whisrs-ibus/config.toml` | Adapter settings; preserved |
| `~/.config/whisrs-ibus/gateway.key` | Copied dedicated key, mode 0600; preserved |
| `~/.config/whisrs-ibus/gateway-ca.crt` | Optional copied CA, mode 0600; preserved |
| `~/.config/whisrs/config.toml` | Created only if missing; preserved |
| `~/.config/systemd/user/whisrs.service` | Optional setup-owned plain recorder unit; removed only if unchanged and without custom drop-ins |
| `~/.config/systemd/user/whisrs-ibus.service` | Companion unit, 256 MiB cap; tracked by normal installation ownership |
| `~/.config/whisrs/profiles/whisrs-ibus.toml` | Companion's audio/output-suppression profile |
| `~/.local/state/whisrs-ibus/setup.json` | Namespaced shortcut/system-file/recorder-unit ownership; no credential values |
| `~/.local/state/whisrs-ibus/setup-backups/` | Owner-only backups of replaced files, including sensitive files; not uploaded |
| `/etc/modules-load.d/whisrs-ibus.conf` | Optional owned `uinput` load instruction |
| `/etc/udev/rules.d/70-whisrs-ibus-uinput.rules` | Optional owned active-session virtual-keyboard rule |

Files edited after installation are preserved and reported. Cleanup has fixed
names/paths and does not trust an ownership record to supply arbitrary root
destinations. It never removes another application's shortcut or service.
Interrupted file configuration attempts restore unchanged writes from the
transaction. Package installs and verified downloaded caches are retained.
If root prerequisite cleanup cannot finish, ownership is retained for a later
cleanup attempt. An abrupt kill/power failure can require inspecting the
reported files before retrying; setup does not guess ownership of orphan files.

## Disable and remove

Finish dictation first. Use the actual command path printed by setup:

```bash
~/.local/share/whisrs-ibus/venv/bin/whisrs-ibus disable
~/.local/share/whisrs-ibus/venv/bin/whisrs-ibus uninstall --setup
```

The guided cleanup removes unchanged companion files, setup-owned recorder
service, owned GNOME shortcuts and an unchanged launcher. It separately asks
whether to remove the setup-owned uinput files using sudo. It never unloads the
shared kernel module or uninstalls shared Ubuntu packages. Configuration,
credentials, Python environment, cached recorder and private backups remain.
If cleanup is declined or edited resources remain, the result reports that.

Ordinary `whisrs-ibus uninstall` still removes only the companion integration.
Use `--setup` for the extra resources created by the guided installer. A fresh
installation declined at the activation step can be cleaned up without starting
the recorder. A used profile must be restored while its recorder is idle.

## Existing infrastructure-managed installations

Use `./setup.sh --check` first. The installer will not replace your working
managed recorder/adapter. Finish dictation and follow that deployment's reversible
migration procedure to disable its competing adapters and bypass any profile
forcing launcher. Then run the wizard while the companion is disabled.
No production takeover or login-session change is hidden in the guided flow.

## Development and validation

`wizard.py` owns prompts/orchestration; `setup_support.py` owns read-only checks,
verified downloads and file transactions; `shortcuts.py` manages only its two
GNOME slots; `uinput_access.py` is the narrow root helper. `tools/bootstrap.py`
and `setup.sh` start the process before the package is installed. `cli.py`
dispatches setup before trying to load a configuration that may not exist yet.

The tests use temporary HOME/XDG directories and fake APT/systemd/GNOME/root
operations, covering fresh install, activation, cleanup, conflicts, secrets,
checksum refusal and rollback. Real preflight is exercised read-only. This is
not a completed fresh-OS desktop acceptance test. Do not equate mocked package
manager calls with verified Ubuntu package installation on a clean machine.
