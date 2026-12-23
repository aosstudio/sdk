PYTHON ?= python3
INPUTS ?= out/release-inputs
SDK_TEST_OUTPUT ?= out/verification
BUILD_COMMON_PYTHON := $(abspath build-common/python)
export PYTHONPATH := $(BUILD_COMMON_PYTHON)$(if $(PYTHONPATH),:$(PYTHONPATH))
export PYTHONDONTWRITEBYTECODE := 1
export SDK_HOST

ifeq ($(shell uname -s),Darwin)
FETCH_LOCK := lockf -k
else
FETCH_LOCK := flock
endif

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
	$(FETCH_LOCK) "$(INPUTS)/.fetch.lock" $(PYTHON) scripts/inputs.py --out "$(INPUTS)" \
	  $(if $(filter fetch-packages,$@),--packages-only)

build: fetch-packages
	$(PYTHON) scripts/assemble_sdk.py --inputs "$(INPUTS)" --out out/dist

verify: fetch
	mkdir -p "$(dir $(SDK_TEST_OUTPUT))" "$(INPUTS)/gradle-cache"
	bundle="$(SDK_BUNDLE)"; \
	if [ -z "$$bundle" ]; then \
	  asset=$$($(PYTHON) scripts/inputs.py --package-name) || exit; \
	  bundle="out/dist/$$asset"; \
	fi; \
	$(PYTHON) scripts/test_sdk.py --bundle "$$bundle" --jdk "$(INPUTS)/jdk" \
	  --manager "$(INPUTS)/manager" --gradle "$(INPUTS)/gradle" \
	  --gradle-cache "$(INPUTS)/gradle-cache" --inputs "$(INPUTS)/maven" \
	  --project examples/built-in --external-kotlin-project examples/external \
	  $(if $(NATIVE_FEED),--native-feed "$(NATIVE_FEED)") \
	  $(if $(REFERENCE_SDK),--reference-sdk "$(REFERENCE_SDK)") --out "$(SDK_TEST_OUTPUT)"

.PHONY: native-feed agp-feed catalog catalog-releases

native-feed agp-feed:
	$(PYTHON) scripts/native_feed.py --out "$(or $(FEED),out/$@)" --archives $(ARCHIVES)

catalog-releases:
	mkdir -p out/catalog-releases
	for repo in sdk-platform build-tools cmdline-tools platform-tools ndk cmake agp emulator; do \
	  gh api --paginate --jq '.[] | @json' "repos/aosstudio/$$repo/releases?per_page=100" \
	    > "out/catalog-releases/$$repo.jsonl" || exit 1; \
	done

catalog: catalog-releases
	$(PYTHON) scripts/native_feed.py --out "$(or $(FEED),out/catalog)" --releases out/catalog-releases
