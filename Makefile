PYTHON ?= .venv/bin/python
.PHONY: check doctor desktop-check recorder-check stop-check real-check build release
check:
	$(PYTHON) -m compileall -q src tests tools
	$(PYTHON) -m unittest discover -s tests -v

doctor:
	$(PYTHON) -m whisrs_ibus doctor --upstream

desktop-check:
	$(PYTHON) tools/run_desktop_check.py

recorder-check:
	$(PYTHON) tools/run_desktop_check.py --daemon

stop-check:
	$(PYTHON) tools/run_desktop_check.py --stop-reset

.PHONY: reset-before-stop-check
reset-before-stop-check:
	$(PYTHON) tools/run_desktop_check.py --reset-before-stop

real-check:
	$(PYTHON) tools/run_desktop_check.py --real

build:
	$(PYTHON) -m build

release:
	$(PYTHON) tools/release.py

.PHONY: recovery-check
recovery-check:
	$(PYTHON) tools/recovery_check.py

# Keep browser rendering outside VS Code, with its sandbox enabled.
DIAGRAM_RUN = systemd-run --user --working-directory="$(CURDIR)" --unit=whisrs-ibus-diagrams --collect --wait --pipe --property=MemoryMax=768M --property=MemorySwapMax=0 --property=RuntimeMaxSec=90s $(PYTHON) tools/render_diagrams.py $(if $(MERMAID_BROWSER),--browser "$(MERMAID_BROWSER)",)
.PHONY: diagrams diagrams-validate
diagrams:
	$(DIAGRAM_RUN)

diagrams-validate:
	$(DIAGRAM_RUN) --validate $(SOURCE)
