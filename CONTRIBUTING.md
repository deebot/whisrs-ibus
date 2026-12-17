# Contributing

Keep the recorder binary, speech server and desktop composition layer distinct.
The extension should remain useful without infrastructure inventory or secrets.

1. Create a system-site-packages venv and install `-e . build` as in README.md.
2. Run `make check` for pure tests; these must not require a desktop or network.
3. Run relevant bounded desktop checks on a real GNOME Wayland session, one at
   a time and while dictation is idle. Never capture the user's microphone or
   insert test text into an existing document automatically.
4. Exercise activation rollback and keyboard restoration for lifecycle changes.
5. Update the compatibility matrix and changelog with measured results.

Keep GTK client widgets out of the production IBus engine process. Do not
construct owning proxies for another client's input context or call Engine
methods from foreign D-Bus clients: those can destroy contexts/change signal
routing. The reset fixture uses an injected main-loop hook instead.

## Creating a release candidate

After reviewing the exact Git tree and committing it:

```bash
git tag v0.1.0
make release
```

This creates a deterministic Git-tree source archive and SHA256SUMS in ignored
`dist/`. `make build` additionally produces wheel/sdist packages. Release
creation does not create a remote, push commits, publish a GitHub repository,
upload artifacts or install the package on a workstation. Review the tagged
content and desktop validation before publication.
