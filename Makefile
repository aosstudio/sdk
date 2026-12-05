PYTHON ?= python3
INPUTS ?= out/release-inputs
SDK_TEST_OUTPUT ?= out/verification
SDK_BUNDLE ?= out/dist/$(shell $(PYTHON) scripts/inputs.py --package-name)
BUILD_COMMON_PYTHON := $(abspath build-common/python)
export PYTHONPATH := $(BUILD_COMMON_PYTHON)$(if $(PYTHONPATH),:$(PYTHONPATH))
export PYTHONDONTWRITEBYTECODE := 1
export SDK_HOST

.PHONY: check fetch fetch-packages build verify package-name

check: export MYPYPATH := $(BUILD_COMMON_PYTHON)$(if $(MYPYPATH),:$(MYPYPATH))
check:
	$(PYTHON) -m ruff format --check scripts
	$(PYTHON) -m ruff check scripts
	$(PYTHON) -m mypy --strict scripts

package-name:
	@$(PYTHON) scripts/inputs.py --package-name

fetch fetch-packages:
	mkdir -p "$(INPUTS)"
	flock "$(INPUTS)/.fetch.lock" $(PYTHON) scripts/inputs.py --out "$(INPUTS)" \
	  $(if $(filter fetch-packages,$@),--packages-only)

build: fetch-packages
	$(PYTHON) scripts/assemble_sdk.py --inputs "$(INPUTS)" --out out/dist

verify: fetch
	mkdir -p "$(dir $(SDK_TEST_OUTPUT))" "$(INPUTS)/gradle-cache"
	$(PYTHON) scripts/test_sdk.py --bundle "$(SDK_BUNDLE)" --jdk "$(INPUTS)/jdk" \
	  --manager "$(INPUTS)/manager" --gradle "$(INPUTS)/gradle" \
	  --gradle-cache "$(INPUTS)/gradle-cache" --inputs "$(INPUTS)/maven" \
	  --project examples/built-in --external-kotlin-project examples/external \
	  $(if $(REFERENCE_SDK),--reference-sdk "$(REFERENCE_SDK)") --out "$(SDK_TEST_OUTPUT)"
