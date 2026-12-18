# Configuration

Default: `~/.config/whisrs-ibus/config.toml`, respecting `XDG_CONFIG_HOME`.
Use `WHISRS_IBUS_CONFIG=/absolute/path/config.toml` or the global
`--config /absolute/path/config.toml` option **before** the subcommand.

| Setting in `[adapter]` | Purpose |
| --- | --- |
| `listen_port` | Adapter's loopback WebSocket/health port; default 13308 |
| `connection` | `direct` (default, compatible with old configs) or `gateway` |
| `protocol` | `lemonade` (default). Both routes use replacement snapshots, not append-only deltas |
| `lemonade_url` | Direct mode only: HTTP loopback origin for health/catalog checks and optional model load |
| `upstream_url` | `/v1/realtime` WebSocket URL. Direct: loopback WS. Gateway: WSS, or loopback WS through an independently secured route |
| `model` | Actual already-downloaded Lemonade speech model ID in `session.model` |
| `gateway_model` | Gateway only: authorized LiteLLM alias in the handshake query, e.g. `local/whisper-live` |
| `api_key_file` | Gateway only: absolute path or `~/...` to an owner-only regular file containing the dedicated `sk-...` speech key |
| `ca_file` | Optional gateway CA certificate path; omit to use system trust. TLS verification is always enabled |
| `vad_threshold` | Optional Lemonade energy threshold, a finite number between 0 and 1. When set, also requests an 800 ms silence interval |
| `whisrs_binary` | Absolute path, or `~/...`, to the controller; not the daemon |
| `manage_model_load` | Default false. If true, load only an already-downloaded model at recording start; never download |
| `engine_name` | Namespaced IBus identity, default `whisrs-ibus-speech` |

## Direct Lemonade (default)

Start with [examples/config.toml](../examples/config.toml). Direct URLs accept
only `127.0.0.1` and unprivileged ports. The server may run locally, or a remote
server can be reached through your separately established tunnel. For example:

```bash
ssh -N -T -L 127.0.0.1:13306:127.0.0.1:13305 your-user@your-ai-host
```

Verify the SSH host key yourself and use your existing SSH identity. This
project does not create SSH users, trust unknown host keys, or change the
inference server's LAN exposure. Direct mode uses no gateway token.

If `manage_model_load=false`, load the model through Lemonade before recording.
`doctor --upstream` reads the catalog and health and reports whether a session
can use the model; it does not itself load the model. The adapter uses the
Lemonade protocol; other OpenAI-compatible servers are not claimed compatible.

## Lemonade through LiteLLM (optional)

Start with [examples/litellm.toml](../examples/litellm.toml) and the
[gateway setup and policy guide](litellm.md). You supply an existing gateway,
the authorized alias, its actual backend model ID, the dedicated key file and
trusted HTTPS certificate. The client adds `model=<gateway alias>` and
`intent=transcription` to the URL and sends `Authorization` plus
`OpenAI-Beta: realtime=v1` headers. The latter preserves Lemonade's flat VAD
fields through the tested LiteLLM version; it does not select a cloud model.

Gateway mode rejects `lemonade_url` and `manage_model_load=true`. It checks
the authorized catalog before recording but cannot load a model through that
API. Load the existing model at the speech server first, or arrange that in
your operator-managed deployment. `doctor --upstream` reports catalog access
separately from backend readiness; a successful doctor is not proof of model
loading or correct server-side policy.

The private key file must belong to the desktop user, have no group/other
permissions (use `chmod 600`), and contain only the key. Symlinks and credentials
in URLs are refused. HTTP and WebSocket redirects are refused rather than
forwarding a credential. The adapter does not issue, renew or revoke keys.

## Pause detection and connection changes

`vad_threshold` is unset by default, preserving the server's defaults. An
explicit `0.03` helped one tested microphone whose background noise prevented
the default `0.01` energy gate from observing a pause. This is microphone
calibration, not a universal setting or an accuracy improvement. Raising it too
far can miss soft speech. Desk tapping above the threshold can keep a phrase
open on either route; Stop still requests a real final event. No timeout
promotes a draft to final text.

The listener is always loopback-only and rejects browser origins. Unknown
query fields, URL credentials, unsupported protocols and conflicting model
queries are rejected. Only one selected upstream is used: there is no automatic
direct/cloud fallback, replay, batch fallback or model download.

To change settings, disable the companion while idle, edit the config, rerun
`install`, then `enable`. Keep the old config in place until the old service has
stopped so its exit-time keyboard restoration reads the same engine identity.
Switching routes follows this same procedure. The upstream recorder still
connects only to the local adapter, so its profile needs no gateway credential.
