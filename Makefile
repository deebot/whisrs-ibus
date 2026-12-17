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

real-check:
	$(PYTHON) tools/run_desktop_check.py --real

build:
	$(PYTHON) -m build

release:
	$(PYTHON) tools/release.py

.PHONY: recovery-check
recovery-check:
	$(PYTHON) tools/recovery_check.py
