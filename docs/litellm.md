# Optional LiteLLM route to Lemonade

The companion can reach the same local speech model directly or through an
operator-managed LiteLLM gateway. The draft/final experience stays the same:
Lemonade sends replacement hypotheses, IBus displays a revisable underline,
and only a real final event commits ordinary text. A detected pause can finish
a phrase while recording continues; Stop flushes the last phrase.

This integration was tested with **LiteLLM 1.113.4, Lemonade 2026.50.10,
FastFlowLM `whisper-v3-turbo-FLM` and whisrs 0.2.4**. It supports Lemonade's
realtime snapshot dialect through LiteLLM. It does not claim compatibility with
arbitrary cloud realtime models, append-only streams or batch transcription.

See the [component diagram](architecture.md#where-audio-and-text-travel) and
[configuration reference](configuration.md) for both routes.

## Operator prerequisites

1. Provide a running Lemonade server with the chosen model already downloaded
   and loaded. The gateway must have a private route to it, such as a restricted
   SSH relay. The desktop client does not provision this route or server.
2. Configure a realtime alias in LiteLLM. The generic
   [gateway YAML example](../examples/litellm-config.yaml) shows the shape;
   adapt it to your gateway's deployment and database/key-management setup.
3. Keep the alias bound to that authorized backend even when a caller sends a
   different `session.model`. See the version-specific policy requirement below.
4. Terminate TLS with a trusted certificate and permit WebSocket upgrades.
   Create a dedicated key restricted to the speech alias and intended speech
   routes. Do not give the workstation a master, chat or administrative key.
5. Supply the key through a protected file on the desktop, then configure the
   companion. The examples contain paths, not secret values.

Choose your own host names, ports, users and trust source. This repository does
not create gateway accounts, request cloud credentials or expose Lemonade on
the LAN. Inference still runs where the Lemonade backend is installed.

## Configure the desktop

While the companion is idle and disabled, copy
[examples/litellm.toml](../examples/litellm.toml) to your config location and edit
the gateway URL, alias, actual model ID, recorder path and credential paths.
Have the gateway administrator supply the key privately. Store it as a regular
file owned by your desktop user with mode `0600`; keep it out of Git and shell
history. Keep CA verification enabled. Omit `ca_file` when the system already
trusts the gateway's certificate.

```bash
.venv/bin/whisrs-ibus doctor --upstream
.venv/bin/whisrs-ibus install
.venv/bin/whisrs-ibus enable
```

The alias and real model have separate jobs. For example,
`gateway_model="local/whisper-live"` selects an authorized deployment during
the WebSocket handshake, while `model="whisper-v3-turbo-FLM"` identifies its
Lemonade recognizer in the session update. `protocol="lemonade"` tells the
adapter that interim text replaces the previous hypothesis.

The adapter sends `OpenAI-Beta: realtime=v1` only on the gateway WebSocket.
Without it, the tested LiteLLM version translates flat
`session.turn_detection` into `session.audio.input.turn_detection`; Lemonade
does not consume that shape and can silently keep default pause settings.
This compatibility header preserves the intended wire format. It is unrelated
to the hardware used by FastFlowLM.

## Server-side model binding in the tested version

In the reviewed LiteLLM 1.113.4 source, the existing transcription policy binds
the nested OpenAI transcription model, but Lemonade also consumes a top-level
`session.model`. An authorized alias alone did not bind that field. Client
validation cannot enforce this boundary against other callers.

The working deployment therefore uses a small, checksum-guarded server overlay.
An optional **offline operator helper** is included in
[contrib/litellm](../contrib/litellm/README.md). It extends the existing policy
to bind the top-level model and preserves the nested policy. It also binds the
configured ASR deployment if a caller omits transcription intent. Other
conversation deployments are left alone.

The helper does not install or activate anything. Apply that reviewed overlay,
or an equivalent verified server-side fix, before relying on restricted keys
for this version. Do not patch newer LiteLLM versions blindly or disable the
checksum guard. Test model-switch attempts with and without transcription
intent, authorization failures and non-default VAD acknowledgements after a
gateway upgrade. Restrict key routes/aliases separately as well.

## Diagnostics and limits

`doctor` validates the local credential file, TLS trust configuration and
desktop prerequisites. `doctor --upstream` also performs an authenticated
catalog GET. Neither starts recording, types text, opens a speech session,
loads weights nor verifies server-side model binding. A catalog success
reports `backend_readiness_verified=false` deliberately.

For a real speech check without a microphone, run the bounded fixture while
the recorder is idle and keep its temporary editor focused:

```bash
WHISRS_IBUS_CONFIG=/absolute/path/gateway.toml make real-check
```

It sends two generated utterances, observes drafts and two final phrases before
Stop, then checks the flush. It uses only your selected route and existing
model. It does not activate the standalone profile for normal use.

If the backend is offline, a key is refused, TLS fails or the connection closes,
the session fails explicitly. There is no automatic cloud fallback or audio
replay. Previously committed text remains; an unfinished draft can be lost.
Only lifecycle reasons, event counts and aggregate audio levels are logged,
not the waveform, key or transcript. Review the recorder's and gateway's own
logging/retention settings separately.

Pause detection still belongs to Lemonade. See
[microphone calibration](configuration.md#pause-detection-and-connection-changes)
if background noise or tapping prevents automatic commits. LiteLLM does not
decide which words are final.
