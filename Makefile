# The local folder comes from NYC_LOCAL_DIR, or the default in config.py.
export PYTHONPATH := src
export PYTHONDONTWRITEBYTECODE := 1
LOCAL := $(shell PYTHONPATH=src python3 -m nyc_checker.config)
PY := $(LOCAL)/venv/bin/python

.PHONY: setup data download build checks test check-addresses check-city check-speed serve

setup:            ## Create the Python environment
	mkdir -p "$(LOCAL)"
	test -x "$(PY)" || /opt/homebrew/bin/python3.13 -m venv "$(LOCAL)/venv"
	"$(PY)" -m pip install -q -r requirements.txt

data: download build checks   ## Download, build and check (about 6 minutes)
download:
	"$(PY)" -m nyc_checker.data.download
build:
	"$(PY)" -m nyc_checker.data.build
checks:
	"$(PY)" -m nyc_checker.data.checks

test:             ## Unit and safety tests
	"$(PY)" -m pytest -q
check-addresses:  ## Address matching scores
	"$(PY)" evals/check_addresses.py --large 5000
check-city:       ## Compare 10 buildings with the city API
	"$(PY)" evals/check_against_city.py
check-speed:      ## Time every tool
	"$(PY)" evals/check_speed.py

serve:            ## Run the MCP server over stdin and stdout
	"$(PY)" -m nyc_checker.mcp_server
