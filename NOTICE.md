# Attribution and project boundary

whisrs-ibus is an independent companion maintained by deebot and contributors.
It is not an official whisrs release or a replacement for whisrsd.

- [whisrs](https://github.com/y0sif/whisrs), by its contributors, supplies the
  recorder and control protocol. The tested release is 0.2.4 (MIT). Its binaries
  and source are not bundled in this repository or our release archive.
  The optional guided installer downloads that pinned minimal release over
  HTTPS, verifies SHA-256 and retains its licence/readme beside the binaries.
- [Lemonade](https://github.com/lemonade-sdk/lemonade) supplies the speech API.
  The tested backend is FastFlowLM running a pre-existing Whisper model. Model
  weights, FastFlowLM and Lemonade are not bundled here.
- Python's `websockets` package is a runtime dependency, installed separately.
- GNOME IBus/GLib/Gio and PyGObject are system dependencies, installed separately.
- The optional documentation renderer downloads a checksum-pinned
  [Mermaid](https://mermaid.js.org/) 10.9.3 browser bundle into an ignored cache;
  it uses an existing browser. Mermaid and browser binaries are not bundled.

Our Python composition adapter and integration tests originated in a private
infrastructure project. This repository starts new history containing only the
selected enhancement and generic examples. The earlier X11 adapter, OpenWhisper
client, SSH configuration and infrastructure automation are outside this project.

See LICENSE for the MIT licence covering this repository. Dependencies retain
their own licences. No transcription accuracy or inference-speed improvement is
claimed; the added feature is revisable desktop composing text.
