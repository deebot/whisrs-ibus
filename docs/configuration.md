# Configuration

Default: `~/.config/whisrs-ibus/config.toml`, respecting `XDG_CONFIG_HOME`.
Use `WHISRS_IBUS_CONFIG=/absolute/path/config.toml` or the global
`--config /absolute/path/config.toml` option **before** the subcommand.

| Setting in `[adapter]` | Purpose |
| --- | --- |
| `listen_port` | Adapter's loopback WebSocket/health port; default 13308 |
| `lemonade_url` | HTTP loopback origin for read-only health/catalog checks and optional model load |
| `upstream_url` | WebSocket loopback URL ending in `/v1/realtime`; model query is added automatically |
| `model` | Your already-downloaded speech model ID |
| `whisrs_binary` | Absolute path, or `~/...`, to the controller; not the daemon |
| `manage_model_load` | Default false. If true, load only an already-downloaded model at recording start; never download |
| `engine_name` | Namespaced IBus identity, default `whisrs-ibus-speech` |

Both URLs accept only `127.0.0.1` and unprivileged ports. Credentials, unknown
query parameters and browser-origin WebSocket connections are rejected. The
listener remains loopback-only. A remote server must be reachable through a
separately established tunnel or forwarding service. For example:

```bash
ssh -N -T -L 127.0.0.1:13306:127.0.0.1:13305 your-user@your-ai-host
```

Verify the SSH host key yourself and use your existing SSH identity. This
project does not create SSH users, trust unknown host keys, or change the
inference server's LAN exposure. There is no cloud fallback or gateway token.

If `manage_model_load=false`, load the model through Lemonade before recording.
`doctor --upstream` reads the catalog and health and reports whether a session
can use the model; it does not itself load the model. The adapter uses the
Lemonade protocol; other OpenAI-compatible servers are not claimed compatible.

To change settings, disable the companion while idle, edit the config, rerun
`install`, then `enable`. Keep the old config in place until the old service has
stopped so its exit-time keyboard restoration reads the same engine identity.
