# whisrs-ibus

A GNOME Wayland companion for **whisrs** that shows provisional transcripts from
[Lemonade Server](https://github.com/lemonade-sdk/lemonade) as **revisable composing
text**, then commits finalized phrases.

## Why this companion exists

Speech recognition models can revise their predictions as they receive more
audio. While you speak, a recognizer might produce successive hypotheses such as:

```text
Draft:          Send the file to Anna
Revised draft:  Send the file to Hannah
Final:          Send the file to Hannah tomorrow.
```

A dictation client may wait for finalized text before inserting it into your
application. With batch dictation, that can mean waiting until recording stops.
Streaming clients can deliver finalized phrases earlier, but the evolving draft
may still be invisible in the field where you are writing.

That delay can make speaking feel less responsive than typing: you are producing
words, but cannot yet see them taking shape.

**whisrs-ibus makes the recognizer's evolving draft visible at the text caret.**
It extends [whisrs](https://github.com/y0sif/whisrs) using Linux's
[IBus input-method framework](https://github.com/ibus/ibus):

- Provisional text appears as an underlined draft while you speak.
- New predictions replace that draft as more audio arrives.
- A finalized phrase becomes ordinary, permanent text, allowing dictation to continue.

This uses IBus's separate
[pre-edit and text-commit mechanisms](https://ibus.github.io/docs/ibus-1.5/IBusEngine.html).
The current implementation targets compatible text fields on GNOME Wayland,
including the tested Text Editor and native VS Code/Codex configurations.

Related dictation tools include
[OpenWhisper](https://github.com/Knuckles92/OpenWhisper) and
[Wispr Flow](https://wisprflow.ai/). This project focuses specifically on
presenting revisable recognition output inside the application you are using.

## See the difference

**Comparison video: coming soon.**

The planned video will show the same speech recognizer and application:

- **Without the companion:** the original whisrs output behavior.
- **With the companion:** visible drafts, recognition corrections and finalized phrases.

We will record the software versions and configuration alongside the comparison,
then add the video link here.

## Project status

**Status: experimental, unreleased 0.2.0 development candidate.** The
previous tagged preview is 0.1.0. This is an independent extension, not an
official whisrs release. The upstream recorder already supports streaming;
this companion adds the underlined, self-correcting draft inside compatible
application fields. It does not change model accuracy or inference speed.

Source: [deebot/whisrs-ibus](https://github.com/deebot/whisrs-ibus).
The [v0.1.0 source tag](https://github.com/deebot/whisrs-ibus/tree/v0.1.0) is an
experimental preview. Clone this repository or unpack its source archive to
follow the installation instructions below.

## How it works

![Detailed workstation, speech-server and live-draft flow](docs/diagrams/overview.png)

[Zoomable SVG](docs/diagrams/overview.svg) · [Mermaid source](docs/diagrams/overview.mmd)


The purple adapter is supplied by this project. The other boxes show your
existing recorder, desktop input framework and speech server. The diagram
includes direct local/SSH routes and an optional authenticated LiteLLM route
to the same Lemonade recognizer; choose one. Ports and the shortcut are examples.
See [where audio and text travel](docs/architecture.md#where-audio-and-text-travel)
for the route, service and hardware details.

The adapter receives a complete provisional hypothesis, replaces only the
composing draft, and commits the corrected phrase after a final event. A pause
can finalize one phrase while recording continues. Stop flushes the last phrase.
Cancel discards the uncommitted draft; already committed text remains.

A replaceable transcript must not be sent directly to an append-only typing
profile: that can duplicate text or freeze provisional mistakes.

See [the sequence and design](docs/architecture.md) for the draft/final protocol
and input-method boundaries.

## Choose the speech API route

| | Direct [Lemonade](https://github.com/lemonade-sdk/lemonade) (default) | Through LiteLLM (optional) |
| --- | --- | --- |
| Desktop connection | Loopback WS to local Lemonade or your SSH tunnel | Verified WSS to your gateway, or independently secured loopback WS |
| Authentication | Your tunnel's SSH identity if remote | Dedicated speech-only key file and trusted gateway certificate |
| Model selection | Actual Lemonade model ID | Gateway alias plus its actual Lemonade model ID |
| Model loading | Preload yourself, or opt into loading existing weights | Preload on the speech server; gateway mode has no model-management API |
| Example | [config.toml](examples/config.toml) | [litellm.toml](examples/litellm.toml) |

Both routes use Lemonade's replacement-snapshot protocol and the same IBus
draft/final logic. Existing direct configurations continue to work. A pause
commits text when the recognizer detects silence; background noise or tapping
can delay that on either route. Optional microphone calibration is documented
in [configuration](docs/configuration.md).

The tested gateway route needs a version-specific compatibility header (sent
automatically) and a verified server-side model binding policy. See the
[LiteLLM setup and limitations](docs/litellm.md), including the optional offline
operator helper for the reviewed LiteLLM 1.113.4 source. There is no automatic
cloud fallback or generic cloud-realtime compatibility claim.

## Tested scope and prerequisites

- Ubuntu 24.04 GNOME **Wayland**, Python 3.12. Python 3.11+ is required by the package;
  other distributions and Python versions have not had desktop acceptance tests.
- Existing [whisrs/whisrsd 0.2.4](https://github.com/y0sif/whisrs/releases/tag/v0.2.4).
  The preview's `doctor` checks that version; no recorder binaries are bundled.
- Native IBus/PyGObject bindings, a running user D-Bus session and a normal keyboard.
- A reachable [Lemonade API](https://github.com/lemonade-sdk/lemonade) and an
  already-downloaded transcription model. The verified model/backend combination
  is `whisper-v3-turbo-FLM` with FastFlowLM.
- Text Editor and native VS Code/Codex are the validated application paths from
  the original integration. They must be retested after standalone activation.
  Native VS Code needs Wayland input-method support; see [compatibility](docs/compatibility.md).

The companion runs on the desktop, not in Docker. A separate AI server, VM,
Proxmox installation, NPU, cloud account and Ansible are not dependencies of the
adapter itself. Your chosen speech backend determines where inference runs.

## Guided installation

Have a running [Lemonade server](https://github.com/lemonade-sdk/lemonade)
and a downloaded transcription model ready. For a remote direct connection,
start your SSH tunnel first. For LiteLLM, have the gateway address, speech alias,
key file and trusted certificate ready. The installer sets up the desktop
companion; it does not install servers, create tunnels or download model weights.

From a downloaded source checkout, run this in your normal Ubuntu GNOME Wayland
terminal, **without sudo**:

```bash
./setup.sh
```

1. Choose **Install/update** and approve any required desktop packages and the
   dedicated Python environment. Enter any requested sudo password in your terminal.
2. Choose **local Lemonade**, **Lemonade through an existing SSH tunnel**, or
   **LiteLLM**, then select your model, microphone, pause calibration and shortcuts.
   An existing installation lets you keep saved settings or edit selected ones.
3. Review the plan and approve **Apply**. The installer reuses whisrs 0.2.4 or
   downloads and verifies it if needed, then offers to activate the integration.
4. Accept the optional live test to check drafts, finalization during a pause
   and Stop. Recording starts only when you explicitly start it.

**The speech model must be loaded before dictation.** Direct mode can optionally
load already-downloaded weights; gateway mode requires the server operator to
preload them. A successful connection check alone does not prove recognition works.

For read-only checks, use `./setup.sh --check`. For technical connection fields,
use `./setup.sh --advanced`. To uninstall, run `./setup.sh` and choose
**Uninstall** before any installation starts. Configuration, keys and backups
are preserved; removal of the owned Python environment and recorder download
is optional and defaults to Keep.

See the [full setup guide](docs/setup.md) for prompts, installed files, updates,
conflict handling and cleanup. The manual installation below remains available.

## Install without altering the current recorder setup

From this repository (or an unpacked source release), install the native Ubuntu
bindings if they are missing:

```bash
sudo apt install python3-venv python3-gi gir1.2-ibus-1.0 ibus
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install .
mkdir -p ~/.config/whisrs-ibus
cp -n examples/config.toml ~/.config/whisrs-ibus/config.toml
```

Keep this installation directory in place: the service uses its virtual
environment's absolute Python path. `--system-site-packages` exposes the native
GI bindings; ordinary isolated Python environments cannot see Ubuntu's IBus
bindings. Existing whisrs audio/typing prerequisites remain upstream requirements.

Edit `~/.config/whisrs-ibus/config.toml` to select your **existing** model,
`whisrs` executable and API route. The examples contain no credentials.
The default API port 13306 assumes you have established a tunnel yourself.
If Lemonade runs locally on another port, set its actual loopback origin and
WebSocket URL. The adapter's own listening port must be different and unused.
For LiteLLM, use `examples/litellm.toml` instead and follow the
[gateway guide](docs/litellm.md) before enabling the companion.

```bash
.venv/bin/whisrs-ibus doctor --upstream
.venv/bin/whisrs-ibus install
```

`doctor` is read-only: it does not record, select an input method or load a model.
`install` writes the companion's user unit and a **separate** whisrs profile. It
does not enable either, edit your base `config.toml`, install a speech model,
register a shortcut or start recording. It refuses to overwrite an unmanaged
profile/service. Run without sudo.

See [configuration](docs/configuration.md), [installed files and recovery](docs/operations.md)
and [the upstream project](https://github.com/y0sif/whisrs) for prerequisite setup.

## Enable, compare, and return to the original experience

Finish any dictation first. With the original whisrs daemon running and idle:

```bash
.venv/bin/whisrs-ibus enable
```

This saves the actual running profile, starts the memory-limited adapter,
checks its readiness, and selects the `whisrs-ibus` profile. A failed enable
waits for the asynchronous recorder restart before deciding it failed. Rollback
verifies restoration of the previous profile and stops the companion, retaining
recovery state if restoration cannot be confirmed. Existing
GNOME shortcuts that run `whisrs toggle` / `whisrs cancel` keep their meaning.
The companion never starts the microphone as part of activation.

Click your intended field and use your existing dictation shortcut. Release
its keys before speaking. Stay in that field while the last phrase finalizes.
Do not type or move the cursor during a recording or its finalization wait.

To compare with your original experience, finish recording and run:

```bash
.venv/bin/whisrs-ibus disable
```

This restores the saved profile and disables/stops the companion. `enable`
switches back. The previous profile is not assumed to be `base`. This supports
an A/B comparison using the same microphone, model and speech server.

For removal, while idle:

```bash
.venv/bin/whisrs-ibus uninstall
```

Only unchanged files owned by this installation are removed. Your configuration,
upstream whisrs installation and Python environment are preserved by this
installed command. For optional owned software removal, use the external
`./setup.sh` Uninstall path described above. See the
[operations guide](docs/operations.md) for all paths and failure recovery.

See the [manual A/B procedure](docs/a-b-test.md) to compare the original output
with composing drafts using the same model.

## What the separate service protects

`whisrs-ibus.service` has `MemoryHigh=128M`, `MemoryMax=256M`,
`MemorySwapMax=0` and `OOMPolicy=stop`, plus restart-on-failure and an
`ExecStopPost` keyboard restoration command. It imports IBus/GLib/Gio, not GTK.
Its Python process and resource accounting are separate from your editor.

256 MiB is a maximum, not reserved RAM and not the speech model's memory limit.
The backend/model runs separately. A failure can still lose an uncommitted
draft; this remains an experimental desktop integration.

## Development and verification

```bash
.venv/bin/python -m pip install -e . build
make check           # pure tests, compilation; no desktop or microphone needed
make build           # wheel and source distribution
```

The desktop fixtures require an existing `whisrsd` running idle and a normal
keyboard selected. They open only a temporary test field. Run one at a time
and leave that field focused:

```bash
make desktop-check   # synthetic drafts/finals, no microphone
make stop-check      # reset while waiting for a delayed final result
make reset-before-stop-check # toolkit reset just before Stop dispatch
make recorder-check  # actual whisrsd with silent virtual audio and mock ASR
make real-check      # generated speech through your configured real backend
make recovery-check  # forced probe exit restores the keyboard; no GUI/text
```

All GUI fixtures run in a separate transient user service capped at 256 MiB,
no swap and 45 seconds. The recovery probe is separately capped at 128 MiB and
15 seconds. The tests never record the real microphone. Recorder checks need
`pactl`/PulseAudio compatibility; generated speech needs `libespeak-ng.so.1`.
These are optional test dependencies, not runtime recognition dependencies.
`real-check` uses the selected direct or gateway configuration, expects two
phrases to finalize before Stop, and reports counts rather than transcripts.

The checked-in GitHub workflow runs pure tests and package builds only. It
cannot prove GNOME focus/input compatibility and does not publish releases.
See [contributing](CONTRIBUTING.md) and [validation](docs/validation.md).

## Project files

| Path | Purpose |
| --- | --- |
| `src/whisrs_ibus/engine.py` | WebSocket bridge, IBus delivery, focus/cancellation and keyboard recovery |
| `src/whisrs_ibus/composition.py` | Revisable draft and final-phrase accounting |
| `src/whisrs_ibus/config.py` | Configuration and selected-route validation |
| `src/whisrs_ibus/transport.py` | Direct/gateway transport, protected key file, TLS, Lemonade dialect and aggregate levels |
| `src/whisrs_ibus/installation.py` | User unit/profile, ownership, activation and rollback |
| `src/whisrs_ibus/doctor.py` | Read-only prerequisite and optional model readiness checks |
| `setup.sh`, `tools/bootstrap.py` | Source-checkout entry point before a Python environment exists |
| `src/whisrs_ibus/wizard.py`, `setup_support.py` | Guided configuration, dependency/environment setup, verified recorder and file rollback |
| `src/whisrs_ibus/software_cleanup.py` | Optional source-only removal of owned software after service cleanup, with ownership and in-use checks |
| `src/whisrs_ibus/shortcuts.py`, `uinput_access.py` | Namespaced GNOME bindings and optional narrow root prerequisite helper |
| `src/whisrs_ibus/cli.py`, `__main__.py` | Command entry points |
| `examples/` | Direct/gateway client configurations and generic LiteLLM YAML |
| `contrib/litellm/` | Optional offline, checksum-guarded server policy overlay builder |
| `tests/` | Pure configuration, composition, recovery and management tests |
| `tools/desktop_check.py`, `run_desktop_check.py` | Independently bounded GUI fixtures |
| `tools/speech_fixture.py`, `recovery_check.py` | Synthetic speech and crash-recovery checks |
| `tools/release.py` | Deterministic clean-tag source archive and checksum; no upload |
| `.github/workflows/check.yml` | Unit and build CI with pinned action commits |

## Licence and attribution

MIT. See [LICENSE](LICENSE) and [NOTICE.md](NOTICE.md). whisrs, Lemonade,
FastFlowLM, system libraries and model weights retain their own licences and
are installed separately. No speech audio, credentials or model weights are
included in this repository.
