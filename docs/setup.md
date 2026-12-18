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

The **Reuse existing standalone configuration** question refers to the saved
adapter configuration, normally `~/.config/whisrs-ibus/config.toml`:

| Answer | What happens next |
| --- | --- |
| Yes / Enter | Keep the saved recorder path, speech route, endpoints, speech model, credential paths, model-loading behavior and VAD setting. Skip the connection questions and continue to the shortcut menu. |
| No | Ask whether to back up and replace the saved configuration. After approval, ask for the recorder, direct Lemonade or LiteLLM route, endpoints, model, credentials where needed and optional VAD. Then continue to the same shortcut menu. |
| No to the replacement confirmation | Stop, preserving the existing configuration. |

Choosing No to reuse is how you configure a different route or model; it does
not immediately overwrite anything. The private backup and replacement are
written after the final **Apply workstation setup** approval. Both reuse and
replacement still offer standard/custom/existing shortcuts, install the
companion integration, check readiness and ask separately about activation.
The earlier Ubuntu packages/Python environment step may already have completed
before you reach this question; declining later steps keeps those files.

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
4. **Reuse or configure the recorder and connection.** Accept an existing
   standalone configuration to skip these questions, or configure a new one.
   For a new/replacement configuration, reuse supported whisrs 0.2.4 and its sibling
   daemon, or choose `download`. After plan approval, download obtains the pinned minimal release
   (about 19 MB) over HTTPS and verifies its SHA-256 before execution. Only
   `whisrs`, `whisrsd`, `LICENSE` and `README.md` are extracted; upstream install
   scripts/sidecars are not run. No model is downloaded.
5. **Select the connection and controls.** New/replacement configurations ask
   direct/gateway, port, model, endpoints and optional calibrated VAD threshold.
   Reused configurations keep those settings. Both paths show the shortcut menu.
   New/replacement configurations also ask mic/language defaults for a missing
   recorder base config; an existing base config is preserved. Gateway keys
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

Yes/No questions display both choices. The uppercase letter is the answer used
when you press Enter without typing:

| Prompt ending | Enter chooses | To choose the other answer |
| --- | --- | --- |
| `[y/N]` | No | Type `y`, then Enter |
| `[Y/n]` | Yes | Type `n`, then Enter |

For example, `Install these packages using sudo in this terminal [y/N]: y`
is a valid explicit Yes. The default stays No for package installation,
environment installation, applying the plan and starting services; pressing
Enter alone does not approve those changes. Reusing configuration defaults to
Yes. The separate shortcut menu defaults to keeping an existing usable pair (option 1),
or using suggested keys when no usable pair exists (option 2).

**Where the speech route is chosen:** with a new configuration, the
`Speech route: direct or gateway [direct]` question selects either direct
Lemonade (possibly through an existing SSH tunnel) or the LiteLLM gateway.
When a configuration already exists, setup displays its full file path and
the referenced recorder executable, gateway key and CA certificate paths, where
configured. Only paths are shown before the reuse question; configuration values,
file contents and comments are not displayed. Answering Yes keeps the saved route, validates its server access, and skips the
endpoint/model questions. Failed checks can be retried, or you can choose to
configure a replacement. Answer No to configure a replacement, then confirm
the private backup and select the new route. This also asks for the connection
settings again; setup does not automatically transfer credentials to a new route.

- For a new configuration, the direct route is the default; the gateway route is explicit.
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
- The shortcut menu defaults to keeping existing usable GNOME bindings, otherwise suggested keys; activation defaults to No.

The installer reads **GNOME's registered custom shortcuts for the selected
recorder**, displays the actual start/stop and cancel keys, and checks known
GNOME reservations. It does not read shortcut defaults from whisrs's TOML or
write shortcut choices into that file. GNOME runs `whisrs toggle` and
`whisrs cancel`; the recorder's `[hotkeys]` section is left unchanged.

For example, when a usable existing pair is present:

```text
Existing GNOME shortcuts for the selected recorder:
  Start/stop: Super+Shift+W
  Cancel: Super+Shift+D
  1. Keep existing GNOME shortcuts
  2. Use suggested shortcuts: Super+Shift+W = start/stop; Super+Shift+D = cancel
  3. Choose custom GNOME shortcuts
  4. Skip shortcut changes / use terminal commands
Shortcut choice [1]:
```

Super is the Windows-logo key. If either action is missing or the existing pair
has a known conflict, setup reports that, marks option 1 unavailable and defaults
to option 2. It never silently registers a shortcut when Keep is selected.

- **Option 1** preserves existing GNOME bindings, including their ownership.
  User-created bindings are not adopted for later removal by this installer.
- **Option 2** registers the suggested keys or reuses matching existing bindings.
- **Option 3** asks separately for custom start/stop and cancel keys, with W/D
  as editable suggestions. For example, enter `Ctrl+Alt+W` and `Ctrl+Alt+Escape`.
  GNOME notation such as `<Control><Alt>w` is accepted too. Include Super, Ctrl
  or Alt; ordinary typing and Shift-only combinations are refused. Letters,
  digits, F1-F24 and named keys such as Escape, Return, Tab, space and arrow keys
  are supported. The two actions must have different combinations.
- **Option 4** leaves all shortcut settings unchanged, even if none exist.
  Setup prints the exact terminal controls using your selected recorder path:

```bash
/home/your-user/.local/bin/whisrs toggle   # start; run again to stop
/home/your-user/.local/bin/whisrs cancel   # cancel pending dictation
```

The companion must be enabled before dictating; if activation was declined,
setup prints its `enable` command. The plan/completion messages show selected
keys, or discovered existing GNOME keys when preserved, plus terminal commands.

Known GNOME built-in bindings and other GNOME custom bindings are checked as
soon as suggested/custom keys are selected, and checked again before applying
the plan. Conflicts offer Retry / Change / Cancel. Change returns to this menu
without repeating server/model questions. Existing bindings are never
silently overwritten to resolve a conflict. The suggested cancel key is
Super+Shift+D because GNOME reserves Super+Shift+Escape for
`cancel-input-capture`. Older configured shortcuts are preserved unless you
explicitly select and approve replacement of installer-owned bindings.
Extensions and other global shortcut managers may need their own conflict
review. Existing upstream `[hotkeys]` settings block adding GNOME bindings until
that potential duplicate is resolved or option 4 is selected. Setup never
registers upstream raw keyboard readers. Custom bindings use the same owned
slots, rollback and cleanup rules as suggested bindings; edited bindings and
unrelated existing shortcuts are preserved.

## Input and server validation

Only the Lemonade replacement-snapshot speech protocol is currently supported,
through direct access or LiteLLM. Server-specific catalog/health checks live in
`src/whisrs_ibus/setup_validation.py`, separate from prompt/installation logic.
This leaves room for future adapters without claiming compatibility with other
speech protocols or chat-only endpoints.

Required inputs show examples explicitly labelled **example**, not default.
Pressing Enter never adopts an example as a real endpoint or credential path.
Optional blank values are labelled, such as **blank = Lemonade server default**.
The recorder executable/version, sibling daemon, port, endpoint syntax, key
permissions and CA file are checked as their inputs become available.

Endpoints and credentials come before model selection. Read-only catalog and
health requests have bounded timeouts, disabled environment proxies, TLS
verification and refused redirects. The direct catalog offers up to 30 IDs
(downloaded/preferred entries first); an exact ID from the full catalog is also
accepted. Catalog membership alone does not prove speech compatibility. Model
presence, explicit download status and loaded/allowed-to-load readiness are
checked separately. Setup never loads or downloads a model during these checks.

A gateway probe checks the alias authorized by the supplied key. Its backend
model ID may not be exposed, so the wizard states that backend existence/loading
are **unverified**. It does not silently bypass the gateway to inspect Lemonade.
Both routes also check that the realtime endpoint accepts a WebSocket upgrade,
then close without sending audio or a session update. This proves endpoint
access, not successful recognition or the operator's gateway model-binding policy.

Failed checks offer:

```text
1 = retry check, 2 = change input, 3 = cancel setup [3]:
```

Retry is useful after bringing up an SSH tunnel or loading a model in Lemonade.
Change reasks the input, or the endpoint/credential group for a server failure.
Cancel preserves the existing configuration. Packages/the dedicated environment
installed earlier remain. No automatic alternate endpoint, cloud fallback,
privilege escalation, microphone recording or model download is performed.
A reused configuration is checked too; choosing Change then goes through the
normal replacement/backup confirmation. Final checks after installation still
run because server availability can change between prompts and activation.

## Every setup question

These are in execution order; direct and gateway questions are alternative
branches. A reused adapter configuration skips questions 5–17 and 21–22, but
still offers the shortcut menu. Defaults are used when you press Enter.

| # | Question | When asked | Default | Purpose |
| --- | --- | --- | --- | --- |
| 1 | Install these packages using sudo in this terminal? | Ubuntu prerequisites are missing | No | Approve installing the listed shared Ubuntu packages. Sudo may separately request your workstation password. |
| 2 | Create/update this dedicated environment and install this source checkout? | `./setup.sh` bootstrap | No | Install this checkout into `~/.local/share/whisrs-ibus/venv`. |
| 3 | Reuse the existing standalone configuration? | Adapter config already exists | Yes | Keep its connection/model/recorder settings and skip those configuration questions. File paths are shown first. |
| 4 | Replace configuration after saving an owner-only backup? | Answered No to question 3 | No | Approve planning a replacement; the backup/write happens after final Apply approval. Declining stops setup. |
| 5 | Existing whisrs 0.2.4 controller path, or download? | New/replacement configuration | Detected controller path, otherwise `download` | Reuse the recorder program or obtain the verified upstream recorder after plan approval. This is not a model download. |
| 6 | Speech route: direct or gateway? | New/replacement configuration | `direct` | Choose direct Lemonade access or LiteLLM-to-Lemonade access. |
| 7 | Adapter loopback port? | New/replacement configuration | `13308` | Select the workstation port through which whisrs sends audio to the companion. This differs from the server/tunnel port. |
| 8 | Lemonade HTTP loopback origin? | Direct route | `http://127.0.0.1:13306` | Address the local Lemonade server or an already-running SSH tunnel for HTTP model management/checks. |
| 9 | Lemonade realtime loopback URL? | Direct route | HTTP origin converted to `ws://` plus `/v1/realtime` | Set the live-audio WebSocket destination. |
| 10 | LiteLLM WSS URL, ending /v1/realtime? | Gateway route | None; required | Set the gateway's secure realtime endpoint. |
| 11 | Authorized LiteLLM speech alias? | Gateway route | `local/whisper-live` | Choose the gateway deployment authorized for your speech key. |
| 12 | Protected speech key file path, or paste for hidden input? | Gateway route | Existing own `gateway.key` path if present; otherwise required | Read a dedicated key from a protected file, or type `paste` to enter it privately in the next question. |
| 13 | Dedicated LiteLLM speech key (hidden)? | Answered `paste` to question 12 | None; required | Enter the key without displaying its characters. Setup stores it in an owner-only file. |
| 14 | Trusted CA certificate path, blank for system trust? | Gateway route | Blank: system trust | Provide a CA certificate file if the gateway certificate is not trusted by the operating system. TLS verification stays enabled. |
| 15 | Actual Lemonade speech model ID? | After server catalog access succeeds | `whisper-v3-turbo-FLM` when available (always suggested in gateway mode) | Direct: select a listed number or exact catalog ID; explicitly undownloaded models are rejected. Gateway: enter the backend ID; existence/loading remain unverified. |
| 16 | Load an already-downloaded model at recording start? | Direct route, after model selection | No | Allow loading the downloaded model when dictation starts. Readiness is checked without loading it during setup. |
| 17 | Optional calibrated VAD energy threshold? | New/replacement configuration | Blank: Lemonade server default | Optionally enter a number greater than 0 and less than 1 to override the speech/noise threshold. An override also requests 800 ms of silence. |
| 18 | Shortcut choice? | Both reused and new/replacement configurations | `1` with an existing usable pair; otherwise `2` | 1: keep existing GNOME keys; 2: suggested keys; 3: custom keys; 4: unchanged shortcuts/terminal commands. |
| 19 | Start/stop transcription shortcut? | Shortcut option 3 | `Super+Shift+W` | Select the key combination that toggles dictation. |
| 20 | Cancel transcription shortcut? | Shortcut option 3 | `Super+Shift+D` | Select a different key combination that cancels pending dictation. |
| 21 | Microphone device for a new recorder config? | New/replacement adapter configuration | `default` | Supply a microphone device if setup needs to create the recorder base config. An existing base config is preserved. |
| 22 | Language for a new recorder config? | New/replacement adapter configuration | `en` | Supply the language if creating that recorder base config. An existing base config is preserved. |
| 23 | Apply this workstation setup? | Plan validation succeeded | No | Approve applying the reviewed files, any requested recorder download, shortcuts and needed virtual-keyboard prerequisites. |
| 24 | Start the idle recorder and enable the companion now? | Installation/readiness checks succeeded | No | Enable dictation integration immediately. This does not start microphone recording. Declining leaves it installed but disabled. |

An additional Retry/Change/Cancel question appears only after a failed validation.

Sudo password prompts and APT's own package confirmation are separate operating
system prompts, not additional adapter settings. The wizard never collects or
stores your sudo password. The uninstall questions are documented under
[Disable and remove](#disable-and-remove).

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

## Draft stays underlined and does not become final text

Underlining is the revisable draft. Only an actual final event from the speech
server turns it into ordinary committed text. If pauses are not detected,
background microphone noise can leave a draft pending for a long time. Pressing
an ordinary key or changing focus cancels pending dictation and clears that
draft; it must not be silently promoted to a verified final result.

A read-only endpoint check cannot calibrate a microphone. A blank VAD answer
uses the speech server's defaults, which may be unsuitable for that microphone
or room. Logs with many `draft` events, few/no `speech_stopped` or `final`
events, and short `longest_quiet_ms` intervals suggest inspecting VAD and input
noise. They do not prove a model or network failure.

One tested microphone needed `vad_threshold = 0.03` rather than the server's
default gate. The adapter then requests an 800 ms silence interval as well.
That value is a calibration example, not a universal setting: a higher threshold
can miss quiet speech, and desk taps/background sounds can still delay finals.
See [VAD configuration](configuration.md). Reconfiguring and leaving the answer
blank removes that override and returns to server behavior, for either direct
or gateway access.

For an already installed setup, finish dictation, back up the adapter config,
set the calibrated `vad_threshold` in its existing `[adapter]` table, and restart
the idle `whisrs-ibus.service`. Test by speaking a sentence and staying in the
same field through a quiet pause; the underline should disappear on a final
event. Use the actual Stop shortcut to finish the session. Do not press a normal
typing key as a test of finalization while a draft is pending.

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
