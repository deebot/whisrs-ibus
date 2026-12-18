# Recognition and composition are separate

The upstream whisrs recorder captures microphone audio. Our service owns text
output through GNOME IBus. Lemonade and its model/backend own recognition.
This adds revisable text inside compatible application fields; it does not
invent streaming recognition or modify the recorder binary.

## Where audio and text travel

![Detailed workstation, optional remote server, ports, services and audio/text routes](diagrams/overview.png)

[Zoomable SVG](diagrams/overview.svg) · [Mermaid source](diagrams/overview.mmd)


The purple box is the companion this repository supplies. The recorder, GNOME
IBus, speech server/model and any SSH tunnel are existing components you provide.
The shortcut is an example of a binding to `whisrs toggle`; installation does
not register it automatically. The `whisrs-ibus` profile lets IBus own text output
while the recorder continues to supply audio.

Choose one speech-server route:

- **Remote server:** the adapter talks to workstation loopback port 13306;
  your SSH tunnel forwards to Lemonade on the server's loopback port 13305.
  Audio travels outward and recognition events return over that same tunnel.
- **Local server:** point the configured API URLs directly at Lemonade on the
  workstation. The SSH tunnel and remote server are then unnecessary.
- **Gateway:** use verified WSS to your existing LiteLLM gateway with a
  dedicated speech key. LiteLLM forwards audio/events over its own route to
  Lemonade; the workstation's direct SSH tunnel is unnecessary for this option.
  The gateway is an operator-provided service, not part of this desktop process.

All ports are configurable examples; `127.0.0.1` always refers to the machine
containing its box. Port 13308 is the adapter listener in the example config.
The remote server's SSH port 22 and Lemonade port 13305 are examples, not
hardcoded requirements or services installed by this companion. See
[configuration](configuration.md) for the corresponding URL/model settings.
The optional gateway port 4000 is also an example. Its actual HTTPS listener
may be behind your TLS reverse proxy. See [LiteLLM](litellm.md) for alias/model
binding, the compatibility header, trusted certificates and key restrictions.

Whisper via FastFlowLM on an NPU is the tested recognition combination. The
adapter does not choose inference hardware. Its **256 MiB service cap applies
only to the desktop adapter**, not the speech model, backend or server.

## Draft and finalization sequence

![Provisional drafts, corrections, final phrases and Stop handling](diagrams/architecture.png)

[Zoomable SVG](diagrams/architecture.svg) · [Mermaid source](diagrams/architecture.mmd)


The `lemonade` whisrs profile ordinarily emits completed phrases to its typing
channel. Its other realtime dialects can use append-only deltas. Replacement
hypotheses need a composing surface, not append-only keyboard insertion. We
therefore suppress recorder typing, display replacement drafts through IBus,
and send empty acknowledgements back to the recorder.

The focused input context is captured before speech/model readiness and checked
again before delivery. The engine rejects reported password/PIN purposes,
ordinary physical typing and field changes. Same-field programmatic or mouse
caret changes are not universally detectable. A normal Stop is distinct from
Cancel; its pending draft waits for a real final event instead of being promoted
to final text early. A 30-second timeout bounds finalization waits.
An input reset immediately before shortcut dispatch defers delivery for 180 ms
so a real Stop can retain pending recognition. Ordinary typing and focus
changes still cancel; a timeout never promotes an uncertain draft.

The IBus engine runs GLib on its main thread; an asyncio thread handles network
I/O. Desktop callbacks cross through the main loop, not direct GTK manipulation.
The production process imports IBus/GLib/Gio only. Test editor widgets live in
another process. Crash recovery runs as the service's ExecStopPost command.

All WebSocket clients must be local non-browser clients, one at a time. This is
a per-user desktop helper. Its recorder-facing listener stays on loopback.
Direct mode's upstream also stays on loopback; optional gateway mode uses
verified TLS and a protected key file. Remote connectivity and gateway policy
belong to the operator's deployment. It never silently falls back to cloud
transcription. `transport.py` keeps connection selection separate from
Lemonade's snapshot semantics; choosing a gateway does not change finalization.


## Regenerate the diagrams

The Markdown embeds committed PNG images, so GitHub, Forgejo and ordinary
Markdown previews can display them without a Mermaid renderer. SVG versions
provide a zoomable alternative. Edit the `.mmd` source files in `docs/diagrams/`,
then run from the repository root:

```bash
make diagrams
# Or choose an existing browser explicitly:
make diagrams MERMAID_BROWSER=/usr/bin/brave-browser
```

This uses an existing Chrome/Chromium/Brave executable in a separate user
service capped at 768 MiB, no swap and 90 seconds. Browser sandboxing remains
enabled and a temporary browser profile is used. It downloads a checksum-pinned
Mermaid 10.9.3 JavaScript bundle (about 3.3 MB) into ignored `.local/diagrams/`
on the first run; later runs use the verified cache. It does not install npm
packages, download a browser or upload diagram content to a rendering service.
PNG rendering uses 2x scaling for diagrams up to four million logical pixels
and 1x for larger diagrams to bound framebuffer memory. SVG stays vector-based
and zoomable. The detailed cleanup flow is a separate diagram linked from the
setup guide, keeping the overview readable.

To validate one source without writing images:

```bash
make diagrams-validate SOURCE=docs/diagrams/architecture.mmd
```

Use commas, words or Mermaid's `#59;` entity for a semicolon in sequence-message
labels. A raw semicolon is a Mermaid statement separator and caused the original
sequence diagram to fail parsing. Regenerate and commit the source and both
rendered formats together after edits.
