# The local folder comes from NYC_LOCAL_DIR, or the default in config.py.
export PYTHONPATH := src:.
export PYTHONDONTWRITEBYTECODE := 1
LOCAL := $(shell PYTHONPATH=src python3 -m nyc_checker.config)
PY := $(LOCAL)/venv/bin/python

.PHONY: map public-db app simulate monitor ask eval gate label agreement sample test-sample budget setup data download build checks test check-addresses check-city check-speed serve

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

ask:              ## One question: make ask Q="Has 1785 Townsend Ave, Bronx had heat problems?"
	"$(PY)" -m nyc_checker.agent "$(Q)"
eval:             ## Run the 73 questions once, about 3 cents: make eval NAME=my-change
	"$(PY)" -W ignore -m evals.run --name "$(NAME)"
budget:           ## What has been spent
	"$(PY)" -m nyc_checker.budget
gate:             ## Release check, about 30 cents: make gate NAME=my-change
	"$(PY)" -W ignore -m evals.run --judge --name "$(NAME)"
	"$(PY)" -m evals.gate "$$(date +%F)-$(NAME)"
label:            ## Score answers by hand at http://127.0.0.1:8777
	"$(PY)" -m evals.label
agreement:        ## Compare the judge with the hand scores again, free
	"$(PY)" -m evals.agreement --rescore
sample:           ## Make the tiny database the tests use on GitHub
	"$(PY)" -m evals.make_sample_db
test-sample:      ## The tests as GitHub runs them: tiny database, no keys
	NYC_LOCAL_DIR=/nonexistent NYC_DB_PATH=tests/sample.duckdb "$(PY)" -m pytest -q
app:              ## The page, at http://127.0.0.1:8501
	"$(PY)" -m streamlit run app/main.py --server.address 127.0.0.1
simulate:         ## 22 simulated questions through the app's own code, 3 to 5 cents
	NYC_JUDGE_SAMPLE=0.4 "$(PY)" -W ignore -m evals.simulate
monitor:          ## Score finished conversations, check limits, fill the review queue
	"$(PY)" -W ignore -m evals.monitor
public-db:        ## The copy that may be published: no apartment numbers, no names in notes
	"$(PY)" -m nyc_checker.data.public
map:              ## Where the buildings are, for the map page
	"$(PY)" -m nyc_checker.data.map
