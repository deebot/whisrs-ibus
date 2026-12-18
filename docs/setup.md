# Guided workstation setup

Run this from a current source checkout in your normal Ubuntu GNOME Wayland
terminal. Do not run the script with sudo.

```bash
git switch main
git pull --ff-only
./setup.sh --check  # read-only desktop/conflict check
./setup.sh         # guided installation or update
```

A source archive works too; Git commands are only for a clone. The installer
prints its source directory and Git revision so you can identify an outdated
checkout. It installs that checkout, not a separately fetched release.
`./setup.sh --advanced` exposes individual recorder paths, adapter ports and
realtime URLs. Ordinary installation derives those details for you.

The bootstrap accepts Ubuntu 24.04/26.04, x86-64, Python 3.11+, GNOME Wayland,
a user D-Bus session and user systemd. Actual desktop acceptance has been on
Ubuntu 24.04. A prerequisite check is not a full fresh-OS compatibility test.

## Before starting

You need a running **Lemonade speech server and downloaded transcription model**.
The tested combination is `whisper-v3-turbo-FLM` with FastFlowLM. This installer
supplies the desktop companion; it does not provision Lemonade or LiteLLM.

| Connection choice | Prepare first | Guided address example |
| --- | --- | --- |
| Lemonade on this computer | Local Lemonade API and speech model | `http://127.0.0.1:13305` |
| Lemonade on another computer | An existing, running SSH tunnel | `http://127.0.0.1:13306` |
| LiteLLM gateway to Lemonade | Gateway speech alias, dedicated key, trusted certificate and preloaded backend model | `https://gateway.example:13443` |

For remote direct access, start your tunnel in a separate terminal first:

```bash
ssh -N -L LOCAL_PORT:127.0.0.1:LEMONADE_PORT USER@SERVER
```

Replace those placeholders with your server's details. The installer checks the
connection but does not create SSH keys, accounts or tunnels. A saved loopback
address does not create its listener. For the gateway, see [LiteLLM](litellm.md).
An authorized gateway alias does not prove that Whisper is ready behind it.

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
4. **Apply and check.** Write owned integration files, back up replacements,
   install requested prerequisites and run desktop/server checks. Offer activation;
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

An **idle, verified, installer-owned active adapter** can now be updated directly.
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
| Protected key file or hidden paste | Read an existing private key file or collect hidden input; contents are never printed |
| Trusted CA certificate path | Existing configured CA where available; blank uses system certificate trust |
| Speech model | Direct: listed catalog number or exact model ID. Gateway: actual backend model ID supplied by its operator, distinct from the alias. |
| Load an already-downloaded model at recording start? | Direct only; No. Does not download weights. Gateway mode requires preloading at the server. |
| Microphone device | Keep existing recorder input; otherwise `default`. List detected sound-server sources and resolve the system default without recording. A requested edit changes only `[audio].device`, with backup. |
| VAD calibration | Enter preserves an existing threshold for the same input. Otherwise blank uses server defaults. Enter `server` to explicitly reset; a number changes the threshold. Changing the microphone clears its old calibration. |
| GNOME shortcuts | Keep an existing usable pair, suggested W/D, custom, or skip changes/use terminal commands |
| Apply this setup? | Review changes and private backup paths; No |
| Enable companion now? | No on first installation; Yes when updating a previously active owned adapter. Does not record. |
| Optional guided live test? | No. You start/stop capture using your shortcut. |
| Measure microphone noise and speech? | Separate No-default permission for 3 seconds of quiet plus 5 seconds of speech |
| Save suggested threshold? | Separate No-default confirmation; private backup, then restart only an idle owned active adapter |
| Remove dedicated Python environment? | Source-script uninstall only, after integration cleanup; No. Shows the exact directory and refuses an unowned, referenced or running environment. |
| Remove installer-downloaded whisrs files? | Source-script uninstall only; No. Covers only the verified `upstream/0.2.4` folder, never a recorder installed elsewhere or model weights. |

In advanced mode, the recorder path (or `download`), loopback adapter port and
full realtime URL are separate prompts. Existing settings reuse and replacement
confirmation are also explicit there. `back` navigation is a guided-mode feature.

There is no language question: the current Lemonade snapshot session does not
forward the recorder's language setting. Its speech server/model controls
recognition language. Existing recorder language and unrelated settings remain.
A new base recorder file retains the upstream English default without claiming
that it changes the server session.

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

Run the optional test later with the command printed by the installer:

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
| `~/.config/systemd/user/whisrs-ibus.service` | Owned companion unit, 256 MiB cap |
| `~/.config/whisrs/profiles/whisrs-ibus.toml` | Owned output-suppression profile |
| `~/.local/state/whisrs-ibus/setup.json` | Setup resource ownership, no credentials |
| `~/.local/state/whisrs-ibus/installation.json`, `activation.json` | Companion ownership / previous recorder profile |
| `~/.local/state/whisrs-ibus/setup-backups/` | Owner-only backups of replaced files, possibly containing keys; kept |
| `~/.local/state/whisrs-ibus/live-test.json` | Optional human test answers/counts/timestamp; kept |
| `/etc/modules-load.d/whisrs-ibus.conf` | Optional owned uinput load instruction |
| `/etc/udev/rules.d/70-whisrs-ibus-uinput.rules` | Optional owned active-session virtual-keyboard rule |

Other recorder settings, external shortcuts and edited files are preserved.
Complex recorder TOML layouts that cannot be edited safely are refused rather
than partially rewritten. Concurrent edits are detected before replacement.
File rollback only restores writes that still match this transaction. Failed
installation rollback retains approved packages and downloaded caches. If rollback
cannot fully restore activation or ownership, inspect the reported state before retrying.

## Disable and remove

Finish dictation first:

```bash
~/.local/share/whisrs-ibus/venv/bin/whisrs-ibus disable
~/.local/share/whisrs-ibus/venv/bin/whisrs-ibus uninstall --setup
```

These installed commands remove the integration and keep its software folders.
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

The environment must have its installer marker and virtual-environment metadata.
The recorder folder must match the pinned verification record, with unchanged
files and no added custom files. Symlinked directory roots/ancestors, mounted
filesystems, protected configuration/key/backup paths, remaining customized
integration resources, known service/launcher references and running user processes
prevent removal. Uninspectable processes also cause preservation. Internal
environment symlinks are unlinked without following them outside the directory.
These ownership checks do not automatically adopt or repair unmanaged software.

The source script refuses to delete a directory containing its own code,
interpreter or current working directory. Installed `uninstall --setup` never
offers software deletion: run `./setup.sh` outside the environment for that.
If integration was already removed, the source script can still clean up
leftover owned software directories. A failed filesystem deletion is reported
as potentially partial; it is not labelled successful.
Refused or failed optional software removal makes the source script exit nonzero;
its JSON result reports integration cleanup and each software outcome separately.

**Configurations, keys, CA certificates, backups and shared Ubuntu packages
remain preserved.** Recorders elsewhere, such as `~/.local/bin/whisrs`, remain.
Keeping configuration means the next installer run still detects saved settings;
removing the environment alone is not a blank-configuration test. Selected
software will need reinstalling/downloading when you set it up again. Empty
parent cache directories may remain. Ordinary `uninstall` removes only the
companion integration.

After confirmation, cleanup prints progress as it works: profile restoration,
service stop/disable, each removed file/launcher and each GNOME shortcut (keys
and settings path). It distinguishes **Removed**, **Already absent**, and
**Keeping** with a reason, such as a modified shortcut or declined optional
system-file removal. It finishes by listing existing user-data/software paths
that were kept and any retained owned items. Paths are displayed; credential
and configuration contents are not. A failed operation does not print a
successful removal for that item. The final JSON result is still available.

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
