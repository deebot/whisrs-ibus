# Recognition and composition are separate

The upstream whisrs recorder captures microphone audio. Our service owns text
output through GNOME IBus. Lemonade and its model/backend own recognition.
This adds revisable text inside compatible application fields; it does not
invent streaming recognition or modify the recorder binary.

## Component view

![Microphone, recorder, adapter, speech server and IBus](diagrams/overview.png)

[Zoomable SVG](diagrams/overview.svg) · [Mermaid source](diagrams/overview.mmd)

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

The IBus engine runs GLib on its main thread; an asyncio thread handles network
I/O. Desktop callbacks cross through the main loop, not direct GTK manipulation.
The production process imports IBus/GLib/Gio only. Test editor widgets live in
another process. Crash recovery runs as the service's ExecStopPost command.

All WebSocket clients must be local non-browser clients, one at a time. This is
a per-user desktop helper, not a multi-user authenticated network gateway. It
keeps the upstream on loopback; SSH/TLS or other remote connectivity belongs to
the operator's deployment. It never silently falls back to cloud transcription.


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

To validate one source without writing images:

```bash
make diagrams-validate SOURCE=docs/diagrams/architecture.mmd
```

Use commas, words or Mermaid's `#59;` entity for a semicolon in sequence-message
labels. A raw semicolon is a Mermaid statement separator and caused the original
sequence diagram to fail parsing. Regenerate and commit the source and both
rendered formats together after edits.
