# Guided workstation setup

This guide covers installing, updating, testing and removing the desktop
companion. For the architecture, see [how it works](architecture.md).

## Start the installer

Open a terminal in your normal Ubuntu GNOME **Wayland** desktop session.
Run the script as your desktop user, **without sudo**; enter a sudo password in
your own terminal only when it requests approved system changes.

For a first installation:

```bash
git clone https://github.com/deebot/whisrs-ibus.git
cd whisrs-ibus
./setup.sh
```

A source archive works too: extract it and run `./setup.sh` from that directory.
There is no need to activate a Python environment first; setup manages its own.
It prints the source directory and revision and installs **that checkout**.
Running setup from an old clone does not fetch newer application code.

For an existing clone, enter its directory and update before rerunning setup:

```bash
git switch main
git pull --ff-only
./setup.sh
```

If Git reports local changes, a missing branch or a merge conflict, resolve that
before proceeding; do not discard your changes just to update. Use
`./setup.sh --check` for desktop checks without installation, or
`./setup.sh --advanced` for individual recorder paths, adapter ports and realtime
URLs. Ordinary installation derives those fields.

The bootstrap accepts Ubuntu 24.04/26.04, x86-64, Python 3.11+, GNOME Wayland,
a user D-Bus session and user systemd. Actual desktop acceptance has been on
Ubuntu 24.04. A prerequisite check is not a full fresh-OS compatibility test.

## Before starting

You need a running [Lemonade server](https://github.com/lemonade-sdk/lemonade)
and an **already-downloaded transcription model**.
The tested combination is `whisper-v3-turbo-FLM` with FastFlowLM. This installer
supplies the desktop companion; it does not provision Lemonade or LiteLLM.

| Connection choice | Prepare first | Guided address example |
| --- | --- | --- |
| Lemonade on this computer | Local Lemonade API and speech model | `http://127.0.0.1:13305` |
| Lemonade on another computer | An existing, running SSH tunnel | `http://127.0.0.1:13306` |
| LiteLLM gateway to Lemonade | Gateway speech alias, dedicated key, trusted certificate and preloaded backend model | `https://gateway.example:13443` |

For remote direct access, start your tunnel in a separate terminal first:

```bash
ssh -N -T -L 127.0.0.1:LOCAL_PORT:127.0.0.1:LEMONADE_PORT USER@SERVER
```

Replace the placeholders with your server's details and verify its SSH host key
before connecting. Leave this terminal running while using direct dictation.
For example, local port `13306` forwarding to Lemonade port `13305` means you
enter `http://127.0.0.1:13306` in setup. If your existing tunnel uses local port
`13305`, enter that instead. **Suggested ports are defaults, not discovered
listeners.** The installer does not create SSH keys, accounts or tunnels.

For a gateway connection, ask its operator for the address, authorized speech
alias, actual backend model ID, dedicated **API key** and certificate trust
details. The alias and backend ID are different settings; neither is your
ChatGPT login. Supply the key through a protected file or hidden paste, never
inside a URL. See [LiteLLM operator prerequisites](litellm.md).

The model must be loaded before dictation. Direct mode can optionally load
existing weights at recording start. Gateway mode cannot do that, so preload
the model in Lemonade. Alias authorization does not prove backend readiness.

Internet is normally needed to clone/update the source, install missing Ubuntu
packages and fetch Python dependencies. If no compatible recorder is found,
setup downloads the verified whisrs 0.2.4 minimal archive (about 19 MB) after
Apply. It never downloads model weights. Once installed, a direct local/LAN
speech route does not require internet; the speech server and any SSH tunnel
must remain reachable. A gateway's own upstream route determines its needs.

## The five stages

![Guided installer paths](diagrams/setup.png)

[Zoomable SVG](diagrams/setup.svg) · [Mermaid source](diagrams/setup.mmd)

Before stage 1, choose what to do. This menu appears **before** installing any
Ubuntu packages or creating/updating the Python environment:

| Setup action | What happens |
| --- | --- |
| 1. Install/update | Continue into the five stages below; package/environment changes still require confirmation |
| 2. Uninstall installer-owned integration | Run cleanup directly from this checkout without reinstalling packages; after services stop, separately offer optional owned environment/recorder removal; preserve configuration, keys and backups |
| 3. Check current setup | Read-only desktop checks and, if a saved configuration exists, server/readiness checks; no package/environment changes or microphone capture |
| 4. Exit | Exit before installation or configuration changes |

Enter selects Install/update. Answering No to the later environment-installation
question simply exits; it never means Uninstall. If no ownership records exist,
Uninstall reports that there is no owned integration to remove and preserves
unmanaged files. Cleanup of a busy recorder is refused; finish dictation first.

1. **Prepare tools.** Show source/revision, check the desktop and conflicts, offer
   missing Ubuntu packages, then create/update the dedicated Python environment.
   These package/environment changes happen before the dictation plan is applied.
2. **Choose settings.** Detect the existing installation. A new installation
   walks through connection, microphone, pause calibration and GNOME shortcuts.
   Existing installations get the task menu below. Technical URL/port fields are
   derived; supported whisrs 0.2.4 is detected or a verified download is planned.
3. **Review.** Show route, server/model, microphone, VAD, controls, paths and
   backup location. `Apply` defaults to No. Declining preserves dictation settings;
   previously approved packages/environment changes remain installed.
4. **Apply and check.** Back up replaced files, download the recorder if needed,
   write owned integration files, prepare virtual-keyboard access if needed and
   run desktop/server checks. Offer activation;
   activation starts an idle recorder, not microphone capture.
5. **Optional live test.** Separately offer a human-controlled dictation test.
   You check draft appearance, automatic finalization during a pause, and Stop.
   Optional microphone measurement has its own consent and save confirmation.

Within guided connection/microphone/calibration input prompts, type `back` to
return to the previous section or settings menu without saving that section.
Ctrl+C cancels the wizard. Once Apply has started, failures attempt transaction
rollback; abrupt termination or power failure may require manual recovery.

## Existing installation menu

| Action | Behavior |
| --- | --- |
| Keep saved settings and update the integration | Keep route, endpoints, model, credentials and VAD calibration; validate saved server access without asking all connection questions again |
| Change selected settings | Edit connection/model, microphone, pause calibration or GNOME shortcuts independently, then review/apply or cancel |
| Check the current setup without changing it | Read-only checks inside the settings stage; does not record or verify actual recognition |
| Cancel without changing dictation settings | Exit the settings stage; earlier approved packages/environment changes remain |

For checks without installation, choose Check in the first menu, use
`./setup.sh --check` (desktop prerequisites only), or run installed
`whisrs-ibus doctor --upstream`. Reaching this second settings menu through
Install/update may already have updated the environment in stage 1.

An **idle, verified, installer-owned active adapter** can be updated directly.
Setup pauses it only after Apply and can reactivate it after checks. On an update
failure it restores unchanged previous files and attempts to restore activation.
Busy recorders, unknown/edited service ownership, competing adapters and forced
profile launchers remain blocked. See [operations and recovery](operations.md).
Setup does not take over an infrastructure-managed deployment automatically.

## Questions and defaults

`[Y/n]` means Enter chooses Yes; `[y/N]` means Enter chooses No. A value in
brackets is the default unless explicitly labelled **example**. An example in a
required address/path prompt is guidance, not an automatically usable address.

| Question or choice | Purpose / default |
| --- | --- |
| Setup action | Install/update, Uninstall, Check or Exit before package/environment changes; Install/update is the default |
| Install missing Ubuntu prerequisites? | Explicit sudo package installation; No. Ubuntu may ask its own confirmations. Incomplete driver/kernel package operations must be repaired separately. |
| Create/update dedicated environment? | Install this checkout under `~/.local/share/whisrs-ibus/venv`; No. Native system IBus bindings remain visible. |
| Existing installation action | Keep/update when valid settings exist; otherwise Change settings |
| Where does speech run? | Local Lemonade, existing SSH tunnel, or LiteLLM; defaults reflect the saved route where possible |
| Lemonade address | Existing direct address, otherwise local port 13305 or tunnel port 13306; realtime URL is derived |
| Gateway address | Saved gateway origin or a required HTTPS origin; `/v1/realtime` is derived |
| Gateway speech alias | Must be authorized by your dedicated gateway key; operator supplied |
| Protected key file or hidden paste | Read an existing owner-only API-key file or collect hidden input; contents are never printed. This is not an SSH private key. |
| Trusted CA certificate path | Existing configured CA where available; blank uses system certificate trust |
| Speech model | Direct: listed catalog number or exact model ID. Gateway: actual backend model ID supplied by its operator, distinct from the alias. |
| Load an already-downloaded model at recording start? | Direct only; No. Does not download weights. Gateway mode requires preloading at the server. |
| Microphone device | Keep existing recorder input; otherwise `default`. List detected sound-server sources and resolve the system default without recording. A requested edit changes only `[audio].device`, with backup. |
| VAD calibration | Enter preserves an existing threshold for the same input. Otherwise blank uses server defaults. Enter `server` to explicitly reset; a number changes the threshold. Changing the microphone clears its old calibration. |
| GNOME shortcuts | Keep an existing usable pair, use suggested Super+Shift+W / Super+Shift+D, choose custom keys, or skip changes/use terminal commands |
| Apply this setup? | Review changes and private backup paths; No. Replaced files are saved under `~/.local/state/whisrs-ibus/setup-backups/`. |
| Enable companion now? | No on first installation; Yes when updating a previously active owned adapter. Does not record. |
| Optional guided live test? | No. You start/stop capture using your shortcut. |
| Measure microphone noise and speech? | Separate No-default permission for 3 seconds of quiet plus 5 seconds of speech |
| Save suggested threshold? | Separate No-default confirmation; private backup, then restart only an idle owned active adapter |
| Remove dedicated Python environment? | Source-script uninstall only, after integration cleanup; No. Shows the exact directory and refuses an unowned, referenced or running environment. |
| Remove installer-downloaded whisrs files? | Source-script uninstall only; No. Covers only the verified `upstream/0.2.4` folder, never a recorder installed elsewhere or model weights. |

In advanced mode, the recorder path (or `download`), loopback adapter port and
full realtime URL are separate prompts. Existing settings reuse and replacement
confirmation are also explicit there. `back` navigation is a guided-mode feature.

There is no language question: recognition language is controlled by the speech
server/model. The adapter does not forward the recorder's language setting.

## Activate and use dictation

At the end of setup, accept activation if you want to use dictation now. Its
default is No on a first install; installing files alone does not activate them.
If you declined, start the recorder service first, wait for it to be idle, then
use the enable command printed by setup. With default paths:

```bash
systemctl --user start whisrs.service
~/.local/share/whisrs-ibus/venv/bin/whisrs-ibus enable
```

`enable` requires a running, idle recorder; it does not start that service itself.
Setup's activation prompt handles both services and enables its owned recorder
for future graphical logins. A manually started recorder is not automatically
enabled for future logins by the command above.

Click inside a compatible text field, press and release Start/stop, and speak.
Pause quietly: an underlined draft should become ordinary text. Press Start/stop
again to finish recording and keep the field focused until the final text is
committed. Cancel discards only the pending draft. Neither action sends a chat
message. For application requirements, see [compatibility](compatibility.md).

Setup prints the actual controls and command paths. If `whisrs-ibus` is not on
your shell's PATH, use the printed absolute path; no virtual-environment
activation is needed. If you skip shortcut setup, existing controls are kept
and setup prints the selected recorder's `toggle` and `cancel` commands.

## Shortcuts and controls

GNOME owns the bindings. Setup does not rewrite whisrs TOML `[hotkeys]`.

| Choice | Effect |
| --- | --- |
| Keep existing | Available when a usable Start/stop and Cancel pair is found for the selected recorder |
| Suggested | Super+Shift+W Start/stop, Super+Shift+D Cancel. Super is the Windows-logo key. |
| Custom | Enter and validate two distinct combinations; known GNOME/custom conflicts are reported |
| Skip changes | Preserve all shortcuts and print absolute `whisrs toggle` / `whisrs cancel` commands for existing controls or terminal use |

The old Super+Shift+Escape Cancel can conflict with GNOME input capture. A
conflicting leftover entry does not prevent keeping a separate valid pair;
extras are shown and preserved. Setup only manages its two namespaced slots.
The adapter reads the selected recorder's actual GNOME bindings when each
session begins, so custom Stop/Cancel keys are recognized by its input guard.
Ordinary typing still cancels an uncommitted draft.

## What the checks prove

Direct mode reads catalog/health, checks model membership/download state and
opens/closes the realtime WebSocket without audio. Gateway mode checks key,
certificate trust, authorized alias and WebSocket access. It cannot verify the
backend model catalog or load that model through LiteLLM. Failed validation
provides Retry, Change or Cancel.

Keep these outcomes separate:

- **Installed:** files and owned integration resources exist.
- **Reachable / checks passed:** prerequisite and endpoint checks succeeded.
- **User-confirmed live test:** you observed a revisable draft, pause-finalization
  and successful Stop in your actual application. This is not an accuracy score.

Run the optional test later with the command printed by the installer (this
guided test needs a usable GNOME Start/stop shortcut):

```bash
~/.local/share/whisrs-ibus/venv/bin/whisrs-ibus test
```

It asks you to focus a blank Text Editor or native VS Code document, speak,
pause quietly for five seconds and Stop. It never submits chat messages. The
private result records your Yes/No answers and available aggregate event counts;
it contains no audio or transcript. Missing final events are explicitly reported
as unverified even if you answer Yes. Recording still requires your shortcut.

## Drafts that never become final

Underlining is a revisable draft. Only an actual server final turns it into
ordinary text. Noise and desk taps can prevent silence detection. Ordinary
keys/focus changes cancel that pending draft; they do not prove finalization.
VAD means **voice activity detection**; its threshold affects when microphone
sound is treated as activity rather than a quiet pause.

Preserve a working microphone calibration when updating. Enter now keeps it;
use explicit `server` to remove it. One tested input needed `0.03`, but that is
not universal: raising a threshold can miss quiet speech.

The optional live-test menu offers microphone measurement only after consent:
3 seconds of quiet followed by 5 seconds of normal speech, using the configured
sound-server input. Samples remain in memory; no sample file or transcript is
saved or sent to the speech server for this measurement. Setup proposes an RMS
noise-based threshold only when speech and noise separate sufficiently. You
review it before saving with a private backup. This is a starting heuristic,
not model VAD calibration or a recognition-quality guarantee. Check the quiet
pause again after saving. ALSA-only/custom input names may need manual calibration.

## Files and ownership

XDG paths are respected and must agree between the shell and user systemd.
These are the default locations; credential contents are never displayed.

| Path | Purpose / cleanup |
| --- | --- |
| `~/.local/share/whisrs-ibus/venv/` | Dedicated Python environment; optionally removable from external source script after integration cleanup |
| `~/.local/share/whisrs-ibus/venv/setup-source.json` | Last bootstrap source path/revision, no secrets; removed with environment if selected |
| `~/.local/share/whisrs-ibus/upstream/0.2.4/` | Verified recorder download; optionally removable from source script after verification/in-use checks |
| `~/.local/bin/whisrs-ibus` | Owned launcher symlink; removed only if unchanged |
| `~/.config/whisrs-ibus/config.toml` | Adapter settings; kept |
| `~/.config/whisrs-ibus/gateway.key`, `gateway-ca.crt` | Optional private credential copies; kept |
| `~/.config/whisrs/config.toml` | Recorder base; create if missing or edit only a requested microphone field; kept |
| `~/.config/systemd/user/whisrs.service` | Optional setup-owned recorder unit; remove only if unchanged and without custom drop-ins |
| `~/.config/systemd/user/whisrs-ibus.service` | Owned companion unit, 256 MiB memory cap and no swap; this limits the desktop adapter, not Lemonade or model memory |
| `~/.config/whisrs/profiles/whisrs-ibus.toml` | Owned output-suppression profile |
| `~/.local/state/whisrs-ibus/setup.json` | Setup resource ownership, no credentials |
| `~/.local/state/whisrs-ibus/installation.json`, `activation.json` | Companion ownership / previous recorder profile |
| `~/.local/state/whisrs-ibus/setup-backups/` | Owner-only backups of replaced files, possibly containing keys; kept |
| `~/.local/state/whisrs-ibus/live-test.json` | Optional human test answers/counts/timestamp; kept |
| `/etc/modules-load.d/whisrs-ibus.conf` | Optional owned uinput load instruction |
| `/etc/udev/rules.d/70-whisrs-ibus-uinput.rules` | Optional owned active-session virtual-keyboard rule |

Other recorder settings, external shortcuts and edited files are preserved.
Backups can contain credentials; keep them private. Rollback preserves concurrent
edits and does not undo approved packages or downloaded caches. See
[operations and recovery](operations.md#failure-recovery) for incomplete rollback.

## When something fails

| Symptom | Next step |
| --- | --- |
| `Cannot reach the server` | Check the server is running and the saved address uses your actual port. For remote direct mode, start the SSH tunnel in another terminal. Choose **Change input** to correct the address. |
| Model absent or not downloaded | Select an exact speech-model ID from the Lemonade catalog, or download the model in Lemonade first. A listed model is not necessarily a compatible transcription model. |
| Model not loaded | Load it in Lemonade; direct mode also offers loading existing weights at recording start. Gateway mode needs operator-side preloading. |
| Gateway rejects access or TLS trust | Check the speech alias/key permissions and trusted CA with your operator. Use an address covered by the certificate; do not bypass TLS verification. |
| Another adapter is active / recorder is busy | Finish dictation. Disable the competing deployment with its own tools; setup does not automatically take over another manager's services. |
| Virtual-keyboard access needs a new session | If setup requests it after installing access rules, log out and back in, then rerun setup. |
| Draft stays underlined | Keep the field focused, avoid typing or desk taps, and try a quiet pause. Review [pause calibration](#drafts-that-never-become-final). |
| Works in Text Editor but not VS Code | Check the native Wayland/input-method requirements in [compatibility](compatibility.md). |

For read-only diagnostics:

```bash
~/.local/share/whisrs-ibus/venv/bin/whisrs-ibus doctor --upstream
systemctl --user status whisrs.service whisrs-ibus.service
journalctl --user -u whisrs-ibus.service -n 40 --no-pager
```

`doctor --upstream` checks desktop and server catalog/health access; it does not
record or perform the setup wizard's WebSocket handshake check. Logs report
session reasons and aggregate counts, not transcripts. See
[diagnostics and recovery](operations.md#read-only-diagnostics) before changing
ownership files or manually removing configuration.

## Disable and remove

Finish dictation first:

```bash
~/.local/share/whisrs-ibus/venv/bin/whisrs-ibus disable
~/.local/share/whisrs-ibus/venv/bin/whisrs-ibus uninstall --setup
```

`disable` restores the previous recorder profile and stops the companion.
`uninstall --setup` then removes unchanged owned integration resources while
keeping software folders. An existing recorder managed elsewhere is preserved.
To also choose software removal, use the **external source checkout** instead:

```bash
./setup.sh
# Choose 2: Uninstall
```

First confirm integration cleanup: services stop, the previous recorder profile
is restored where needed, and unchanged owned profile/service/shortcuts/launcher
are removed. Optional uinput file removal still has a separate sudo confirmation.
Only after that, the source script offers two independent choices, default No:

![Detailed uninstall and optional software cleanup](diagrams/cleanup.png)

[Zoomable SVG](diagrams/cleanup.svg) · [Mermaid source](diagrams/cleanup.mmd)

| Optional removal | Exact scope |
| --- | --- |
| Dedicated Python environment | `~/.local/share/whisrs-ibus/venv/`, including its application/dependencies and source metadata; Ubuntu's system Python is unaffected |
| Installer-downloaded recorder | Only `~/.local/share/whisrs-ibus/upstream/0.2.4/`: `whisrs`, `whisrsd`, licence/README and verification record; no model weights |

Software removal requires verified installer ownership and no remaining
service, launcher or running-process references. Modified recorder downloads,
unexpected files, protected paths and unsafe directory layouts are preserved
with an explanation. Run source setup outside the environment/cache being
removed. Installed `uninstall --setup` never deletes its own environment.

The source script can also remove leftover owned software after integration
cleanup was previously completed. Refused or failed optional removal produces
a nonzero exit status and a separate JSON outcome for each folder; a partial
filesystem deletion is not reported as success.

**Configurations, keys, CA certificates, backups and shared Ubuntu packages
remain preserved.** Recorders elsewhere, such as `~/.local/bin/whisrs`, remain.
Keeping configuration means the next installer run still detects saved settings;
removing the environment alone is not a blank-configuration test. Selected
software will need reinstalling/downloading when you set it up again. Empty
parent cache directories may remain. Ordinary `uninstall` removes only the
companion integration.

Cleanup prints **Removed**, **Already absent**, or **Keeping** with a reason
for each resource, then lists preserved paths. An unchanged owned shortcut
means its name, command and key combination still match what setup registered;
an edited shortcut is kept. Configuration and credential contents are not printed.

## Source map and validation

| File under `src/whisrs_ibus/` | Responsibility |
| --- | --- |
| `onboarding.py` | Guided task menu, sections, Back and derived addresses |
| `wizard.py` | Advanced prompts, review/apply, transactions, bootstrap and cleanup |
| `setup_support.py` | Prerequisite/ownership checks, verified downloads, file backups |
| `setup_validation.py` | Audio-free server/catalog/WebSocket checks |
| `software_cleanup.py` | Source-only optional environment/recorder removal, ownership and in-use protections |
| `recorder_settings.py` | Input discovery and guarded microphone-only TOML edits |
| `shortcuts.py` | GNOME shortcut discovery, conflicts and owned slots |
| `controls.py` | Map actual GNOME keys into runtime Stop/Cancel actions |
| `acceptance.py` | Optional human test, aggregate report and consent-gated calibration |
| `uinput_access.py` | Narrow fixed-path root helper |
| `cli.py` | Command dispatch, including `setup`, `test` and cleanup |

`setup.sh` and `tools/bootstrap.py` start installation before the package exists.
Tests isolate HOME/XDG and simulate APT/systemd/GNOME/root operations; socket
fixtures use local mock endpoints. They do not constitute a clean Ubuntu install
or a real-microphone acceptance test. See [validation](validation.md).
