# Recognition and composition are separate

The upstream whisrs recorder captures microphone audio. Our service owns text
output through GNOME IBus. Lemonade and its model/backend own recognition.
This adds revisable text inside compatible application fields; it does not
invent streaming recognition or modify the recorder binary.

```mermaid
sequenceDiagram
    participant R as whisrsd
    participant A as whisrs-ibus
    participant L as Lemonade transcription
    participant E as Focused field through IBus
    R->>A: Start session; audio chunks
    A->>L: Forward audio over an existing local route
    L-->>A: Provisional whole hypothesis
    A->>E: Show underlined composing draft
    L-->>A: Revised whole hypothesis
    A->>E: Replace only the draft
    L-->>A: Final phrase
    A->>E: Commit once; remove underline
    A-->>R: Empty completion acknowledgement
    Note over R,E: Recorder stays active between finalized phrases
    R->>A: Stop: commit buffered audio
    A->>L: Flush remaining speech
    Note over A,E: Retain pending recognition across normal Stop/reset
    L-->>A: Remaining final, or an idle-buffer acknowledgement
    A->>E: Commit remaining phrase if present
    Note over A,E: Restore the previously selected normal keyboard
```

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
