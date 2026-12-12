# Stylist backend: everyday commands. Run `make` (or `make help`) to see them all.
# Each target prints the real command it runs, so you can learn it and run it by hand.

.DEFAULT_GOAL := help
.PHONY: help install test lint format check providers api web-live tunnel tunnel-web linq-register \
        compare compare-google compare-sunburst compare-flare compare-openai open \
        eval-critic eval-critic-nebius eval-critic-openai

RUN := uv run

# Optional filters for compare targets, e.g.:
#   make compare-google PEOPLE=pic3 OUTFITS=nye SCENE="holiday party" YES=1
COMPARE_FLAGS := $(if $(PEOPLE),--people "$(PEOPLE)") \
                 $(if $(OUTFITS),--outfits "$(OUTFITS)") \
                 $(if $(SCENE),--scene "$(SCENE)") \
                 $(if $(YES),--yes)

help: ## Show this list of commands
	@echo "Usage: make <target> [PEOPLE=a,b] [OUTFITS=x] [SCENE=\"...\"] [YES=1]\n"
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "}; {printf "  \033[36m%-18s\033[0m %s\n", $$1, $$2}'

# --- Setup and quality -------------------------------------------------------

install: ## Install dependencies (run once, and after pulling changes)
	uv sync

test: ## Run the offline test suite
	$(RUN) pytest -q

lint: ## Check code style (no changes made)
	$(RUN) ruff check . && $(RUN) ruff format --check .

format: ## Auto-fix code style
	$(RUN) ruff check --fix . && $(RUN) ruff format .

check: lint test ## Everything CI runs: lint + tests (do this before a PR)

# --- Run the app --------------------------------------------------------------

api: ## Run the backend API on http://localhost:8000 (docs: /docs); reloads on code changes
	$(RUN) uvicorn app.main:build --factory --reload --port 8000

web-live: ## Frontend against the backend. Phones: make web-live API=https://<api-tunnel>
	cd ../stylist-web && VITE_API_BASE_URL=$(or $(API),http://localhost:8000) VITE_API_MODE=live npm run dev

# --- iMessage (Linq) -------------------------------------------------------------

tunnel: ## Public HTTPS URL for the local API (Linq webhooks + images). Needs cloudflared.
	@command -v cloudflared >/dev/null || { echo "Install first: brew install cloudflared"; exit 1; }
	cloudflared tunnel --url http://localhost:8000

tunnel-web: ## Public HTTPS URL for the website (put it in .env as PUBLIC_WEB_URL)
	@command -v cloudflared >/dev/null || { echo "Install first: brew install cloudflared"; exit 1; }
	cloudflared tunnel --url http://localhost:5173

linq-register: ## Register the webhook with Linq: make linq-register URL=https://<tunnel>
	@test -n "$(URL)" || { echo "Usage: make linq-register URL=https://<your-tunnel-url>"; exit 1; }
	$(RUN) python scripts/linq_register_webhook.py $(URL)

# --- Try-on comparisons (call real APIs and cost money; asks before running) ---

providers: ## List the try-on providers configured in config.yaml
	@$(RUN) python -c "from app.config import load_config; [print(f'  {p.name:<18} timeout {p.timeout_s}s') for p in load_config().tryon.providers]"

compare: ## Run ALL providers on eval/ photos, then open the results page
	$(RUN) python scripts/compare_providers.py $(COMPARE_FLAGS)
	@$(MAKE) --no-print-directory open

compare-google: ## Run only Google Virtual Try-On
	$(RUN) python scripts/compare_providers.py --only google_vto $(COMPARE_FLAGS)
	@$(MAKE) --no-print-directory open

compare-sunburst: ## Run only OpenAI GPT Image 2.5 Sunburst
	$(RUN) python scripts/compare_providers.py --only openai_sunburst $(COMPARE_FLAGS)
	@$(MAKE) --no-print-directory open

compare-flare: ## Run only OpenAI GPT Image 2.5 Flare
	$(RUN) python scripts/compare_providers.py --only openai_flare $(COMPARE_FLAGS)
	@$(MAKE) --no-print-directory open

compare-openai: ## Run both OpenAI models (Sunburst + Flare)
	$(RUN) python scripts/compare_providers.py --only openai_sunburst,openai_flare $(COMPARE_FLAGS)
	@$(MAKE) --no-print-directory open

open: ## Open the most recent results page in your browser
	@latest=$$(ls -td eval/results/*/ 2>/dev/null | head -1); \
	if [ -n "$$latest" ] && [ -f "$$latest/index.html" ]; then \
		echo "Opening $${latest}index.html"; open "$${latest}index.html"; \
	else echo "No results yet. Run: make compare-google"; fi

# --- Critic evaluation (calls real models; costs cents; asks before running) ---

CRITIC_FLAGS := $(if $(CASES),--cases "$(CASES)") $(if $(YES),--yes)

eval-critic: ## Run every Critic provider on eval/critic/cases.yaml
	$(RUN) python scripts/eval_critic.py $(CRITIC_FLAGS)

eval-critic-nebius: ## Run only the Nebius Critic
	$(RUN) python scripts/eval_critic.py --only nebius $(CRITIC_FLAGS)

eval-critic-openai: ## Run only the OpenAI Critic
	$(RUN) python scripts/eval_critic.py --only openai $(CRITIC_FLAGS)
