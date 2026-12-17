# Local preview validation

Checked 17 December 2026 on an Ubuntu 24.04 GNOME Wayland workstation, using
whisrs 0.2.4 and an existing Lemonade/FastFlowLM `whisper-v3-turbo-FLM` model.
No workstation OS upgrade or model download was part of extraction.

| Check | Result |
| --- | --- |
| Pure tests and compilation | 43 tests passed: draft/final logic, Stop/reset, configuration, model readiness, owned-file protection, profile rollback, concurrent-management refusal and keyboard recovery helpers |
| Standalone doctor | Native bindings, tested recorder version, Wayland session, input prerequisites and loaded model ready; no audio or typing |
| Stop/reset desktop fixture | Corrected final survived a forced reset and delayed completion; no submission; 56.1 MiB peak |
| Released-recorder fixture | Silent virtual audio plus mock ASR committed two phrases while recorder remained active; 66.3 MiB peak |
| Real recognizer fixture | Generated speech through configured real model; provisional draft and a phrase committed before Stop; no microphone; 59.0 MiB peak |
| Forced-exit recovery | Separately bounded probe restored the normal keyboard and left production recovery state unchanged |
| Package build | Wheel and source distribution built from this package; wheel import verified independently of the editable checkout |
| User service syntax | Rendered unit passed `systemd-analyze --user verify` without installation/activation |

GUI checks ran in separate memory-limited services, using only their own test
editor. The recorder fixture created and removed a temporary silent audio
source. They did not select the companion as the user's production profile or
restart the existing dictation services.

## Remaining acceptance checks

- A person should compare original whisrs phrase typing with the revisable draft
  using the same actual microphone and paragraph. That requested A/B exercise
  has not been performed as part of this extraction.
- Full public install/enable/disable on a fresh GNOME user session still needs
  manual acceptance. Management rollback/ownership cases have pure tests; these
  are not a substitute for testing a fresh desktop installation.
- Native VS Code/Codex was manually verified in the original integration. Its
  normal prompt/file behavior should be rechecked after standalone activation.
- Other applications, desktops, distributions, Python versions, whisrs releases
  and speech servers have no compatibility claim from this preview.

The initial version is therefore an experimental companion, not a claim of
production support across arbitrary Linux desktops or improved recognition.
