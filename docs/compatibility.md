# Compatibility and limits

The first preview targets Ubuntu GNOME Wayland with whisrs 0.2.4 and Lemonade's
replacement-interim transcription dialect. It does not introduce a new speech
recognizer or depend on a particular NPU/GPU vendor.

The original adapter was manually verified in GNOME Text Editor, native VS Code
file editors and Codex chat. This extraction retains that behavior; standalone
installation and application acceptance must be distinguished from testing the
original deployment. See validation.md for the current checks.

For native VS Code, the working launch flags were:

```text
--ozone-platform=wayland
--enable-wayland-ime
--wayland-text-input-version=3
```

A tested Snap revision overrode the display backend and used incompatible input
library settings. This finding is specific to that revision, not a universal
claim about every Snap. This companion does not install, close or migrate VS
Code, change its global flags, or copy its sign-in/profile data.

Other Electron fields, desktops, distributions, Python versions and speech
servers are unverified. Password/PIN fields are rejected when the toolkit
reports their purpose. No complete prevention of programmatic cursor changes
or application-specific input behavior is promised.

Each user session permits only one dictation client. Keep other input adapters
idle/disabled when activating this one; it will refuse an occupied local port.
The test suite uses a separately namespaced probe and restores the normal
keyboard, but the GUI tests still temporarily interact with the real input
framework. Run them only while dictation is idle and keep the test field focused.
