# Local preview validation

## Optional software cleanup — 19 December 2026

The external source Uninstall path now offers independent default-No removal
of the installer-owned dedicated environment and the pinned recorder download,
only after integration cleanup. Installed uninstallers preserve these folders.
Configuration, keys, CA certificates, backups and existing recorders elsewhere
remain protected.

| Check | Result |
| --- | --- |
| Source regression suite | 215 tests passed, including independent/default-kept choices, modified/unmanaged/extra files, symlink/mount refusal, protected credentials, running interpreter/process/service/launcher references, directory replacement after review, partial failure reporting and integration-before-software ordering |
| Packaged implementation | Wheel and source archive built; all 215 tests also passed against an independently installed wheel |
| Read-only real-folder checks | Existing dedicated environment ownership/metadata and user-process inspection passed; recorder download folder was absent; nothing was deleted |
| Documentation diagrams | Setup overview and detailed cleanup SVG/PNG generated under the existing 768 MiB service cap; large PNG framebuffers use 1x scaling, with vector SVG retained |

Deletion tests operate on temporary HOME/XDG directories with synthetic recorder
files and fake system commands. They did not uninstall or restart the working
desktop, remove its environment or recorder, or change configuration. The source
runner context is explicitly simulated in wheel tests. Actual fresh-machine
uninstall/reinstall acceptance remains a manual user check.

## Uninstall progress — 19 December 2026

Cleanup now reports each service/file/shortcut operation and retained items.
Paths are shown without configuration, credentials or modified command contents.
Plain CLI uninstall retains JSON stdout and sends progress to stderr.

**193 regression tests passed**, including assertions that removal messages
follow successful deletion, missing files are reported as absent, modified files
are never reported as removed, customized shortcuts and external services are
preserved, and optional root-file cleanup reports declined/failed operations
without losing ownership. Compilation and wheel/source builds passed.

Cleanup tests use isolated HOME/XDG directories and simulated desktop/system
commands. No uninstall, service restart or configuration change was performed
on the working desktop to validate these messages.

## Bootstrap action menu — 19 December 2026

The source bootstrap now asks Install/update, Uninstall, Check or Exit before
any APT/pip/environment preparation. Cleanup runs directly from the checkout;
its ownership checks, explicit confirmation and user-data preservation remain.
The later settings menu offers Cancel instead of a second Uninstall entry.

- **184 regression tests passed**, including early cleanup with missing
  prerequisites, declined cleanup, no owned installation, busy-recorder refusal,
  read-only Check, and Exit/declined installation without accidental cleanup.
- Compilation and package build passed. A real terminal smoke check displayed
  the initial menu and chose Exit; no live cleanup or environment update ran.
- The setup diagram was regenerated (1881 × 3407 logical pixels).

Tests simulate cleanup in isolated HOME/XDG directories. They did not uninstall
or restart the working desktop integration. Fresh-machine acceptance remains
manual, as described below.

## Guided onboarding revision — 18 December 2026

The installer now separates tool preparation, settings, review, application and
optional live acceptance. Its default flow detects an existing installation and
supports targeted edits; `--advanced` keeps individual connection fields.

| Check | Result |
| --- | --- |
| Regression suite | 178 tests passed, including custom GNOME control recognition, preserved VAD/input settings, Back/Cancel, direct/tunnel/gateway selection, private backup handling, idle owned updates, failed-update rollback, consent gates and calibration restart failure |
| Compilation and CLI help | Python sources compiled; bootstrap/setup advanced help and test command available |
| Real workstation preflight | Read-only `./setup.sh --check` passed on the existing Ubuntu 24.04 GNOME Wayland installation; no audio, text insertion, service restart or configuration changes |
| Package checks | Wheel/source archive built; all 178 tests also passed against the independently installed wheel |
| Diagram | Updated setup Mermaid rendered to committed SVG/PNG (1605 × 3084 logical pixels) with sandboxed browser rendering |

Installer tests isolate HOME/XDG and simulate APT/systemd/GNOME/root operations.
Calibration tests use synthetic PCM/level fixtures, not a physical microphone.
The optional test records only human Yes/No answers, timestamps and aggregate
event counts; separate microphone measurement requires explicit consent and
retains no audio file. A threshold suggestion is a noise heuristic requiring a
live pause check, not an accuracy guarantee.

The development run did **not** apply the new installer to the working desktop,
restart its dictation services, change its saved calibration or capture its
microphone. A fresh Ubuntu end-to-end installation and real user walkthrough of
the new optional acceptance flow remain manual checks. Earlier desktop checks
below describe earlier revisions, not new desktop acceptance of this wizard.

## Guided installer candidate — 18 December 2026

The standalone now offers the source bootstrap `./setup.sh`, installed `setup`
wizard, read-only `--check` mode and `uninstall --setup` cleanup. The complete
suite passes **111 tests**. The new cases use temporary HOME/XDG directories
and fake APT/systemd/GNOME/root operations; no package or system-access change
was applied to the live workstation.

- Simulated fresh direct and gateway configuration, idle-recorder activation,
  deactivation/cleanup and credential privacy passed.
- Tests preserve existing services/configuration, conflicting or user-edited
  shortcuts, custom service drop-ins, unmanaged environments and modified files.
- Failed file installation restores the previous owned unit/manifest. Tests
  also cover rollback of newly created root prerequisites and retained ownership.
- Check mode works without a config and performs no downloads. A shell-only
  XDG path mismatch is refused instead of writing files the desktop will not find.
- Real `./setup.sh --check` correctly reported the workstation's active adapters
  and returned a blocked result without changing them. Its help/CLI parsers passed.
- The actual pinned minimal whisrs archive was checksum-verified, only its four
  approved regular files were extracted into a temporary directory, and the
  controller reported 0.2.4. No recorder or microphone was started by that check.
- The setup diagram was rendered to PNG/SVG with the existing bounded browser.
- The generated recorder unit passed `systemd-analyze --user verify` without
  installation/activation. Wheel and source builds succeeded; the installed
  wheel's independent regression run and the extracted source bootstrap help
  entry point were also verified.

Fresh Ubuntu APT/udev/logind installation and first-login desktop acceptance
remain unverified on a clean machine, particularly Ubuntu 26.04. A controlled
fresh desktop test is still required; fake privileged calls do not prove that
system prerequisites were installed successfully. The working dictation
installation was not replaced by this development task.

## 0.2.0 development candidate — 18 December 2026

The first manual activation exposed a recorder-management timing bug after the
checks below: whisrs acknowledges a profile request before restarting. The
installer checked too early, and its rollback request could be refused while
the first restart was pending. Activation/deactivation now waits for the real
idle daemon and matching running/selected profiles, verifies rollback and keeps
recovery state on failure. Six asynchronous lifecycle regressions were added;
the complete suite passes **78 tests**. This patch changes management only;
real-microphone acceptance after updating the manual test installation remains
to be completed by the tester.

The optional gateway support was tested locally after real-microphone acceptance
in the original infrastructure deployment. The standalone source has not yet
replaced that deployment or been published as a new release. Direct mode
remains the default, with the old configuration format accepted.

| Check | Result |
| --- | --- |
| Unit/wire tests and compilation | 72 passed, including credential permissions/symlinks, recorder-profile isolation, TLS defaults, actual loopback auth/header/catalog handshakes, redirect refusal, snapshot semantics, policy binding, VAD validation, old-config compatibility and legacy speech-engine recovery |
| Gateway doctor | Desktop prerequisites, key/trust and authorized catalog passed without audio or typing; correctly reports that backend readiness is not verified by a catalog GET |
| Draft/final desktop fixture | Corrected draft, two exact phrases before Stop and no submission; 55.0 MiB peak |
| Stop/reset desktop fixture | Corrected final survived a reset during the final wait; 54.3 MiB peak |
| Reset-before-Stop fixture | Reset 60 ms before the Stop request retained the real corrected final; 53.9 MiB peak |
| Real LiteLLM speech fixture | Generated two utterances through LiteLLM 1.113.4 to Lemonade 2026.50.10/FastFlowLM; live drafts, two finals before Stop, explicit VAD acknowledgement and final flush passed; 57.4 MiB peak |
| Real direct-Lemonade fixture | Same two-utterance check through the existing desktop SSH tunnel passed, including VAD acknowledgement and automatic commits; 56.8 MiB peak. Production route selection stayed on gateway |
| Released-recorder fixture | Unmodified whisrs 0.2.4, temporary silent source and mock ASR committed two exact phrases while recording continued; 62.2 MiB peak |
| Forced-exit recovery | Normal keyboard restored and the standalone production recovery snapshot left unchanged; no recording or text |
| Operator overlay | Built and compiled against the checksum-verified LiteLLM source without changing the gateway; reduced executable policy tests cover intent omission and preservation of the nested policy |
| Diagram rendering | Both Mermaid sources rendered to PNG and SVG with the existing sandboxed browser |
| Package | Wheel and source distribution built, including the operator helper/examples in the source archive; independent wheel imports and its test suite verified outside the editable checkout |

The first desktop attempt failed safely when the temporary editor did
not receive focus; no text was inserted. Focused reruns passed. A VAD assertion
was corrected to tolerate the server's floating-point representation of
`0.03` as `0.0299999993`; the requested setting was preserved.
Final cleanup also exposed IBus falling back to the legacy enhancement's
registered speech engine. That legacy identity is now excluded from normal
keyboard candidates. Regression tests and a repeated real crash-recovery
probe passed, and the normal keyboard was checked after cleanup.

All speech fixtures used generated or silent audio, not the real microphone.
Only their own bounded temporary editor received text. The existing recorder
profile and infrastructure-managed adapter were not replaced. That deployment
already passed real-microphone acceptance; this distinction matters when
assessing the standalone candidate.

## Initial 0.1.0 extraction — 17 December 2026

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
- The new standalone gateway configuration still needs full install/enable/
  disable acceptance on a fresh desktop. The live gateway fixture is separate
  from production profile activation. A production route-switch/rollback test
  was not part of this standalone port.

The initial version is therefore an experimental companion, not a claim of
production support across arbitrary Linux desktops or improved recognition.
