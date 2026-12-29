.PHONY: install lint test run run-gui dashboard package deb

install:
	./scripts/install-deps.sh

lint:
	./scripts/lint.sh

test:
	./tests/smoke_test.sh

run:
	./monitor.sh

run-gui:
	./monitor.sh --gui

dashboard:
	./monitor.sh --dashboard

# Usage: make package VERSION=6.0.0
package:
	./scripts/package-release.sh $(VERSION)

# Usage: make deb VERSION=6.0.0
deb:
	./scripts/build-deb.sh $(VERSION)
