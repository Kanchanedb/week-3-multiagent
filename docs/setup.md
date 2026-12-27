# Setup and connection checks

Try **Replay Auto** and **Replay Deep Agents** without keys. Live Quick Scan uses Context.dev, Exa or Tavily. Standard and Deep Research also use the selected model account. Auto defaults to a Standard ceiling and can send the scope and excerpts in up to two model requests. An optional semantic review can use the second request after planning. In that case local rules handle the final comparison. Set its ceiling to Quick Scan for zero model calls.

**New research** starts with a blank company field. Only the name is required. For a first test, enter a public company name and choose a Quick Scan ceiling to avoid model calls. If the name is ambiguous, add a product or service and a location. Live Quick Scan can incur search charges.

The optional [LLM judge](briefing-evaluations.md) uses the configured model accounts. **Run LLM judge** can incur one additional model charge outside any research limit. Rating the briefing yourself is free and requires no keys.

## 1. Open the project

For the submission ZIP, extract the archive and open Terminal in the MarketLens folder that contains `app.py`. For the original Mac workspace, run the following command.

```sh
cd "$HOME/Week 3 MultiAgent"
```

The current workspace already has a local Python environment. For a fresh checkout, install [uv](https://docs.astral.sh/uv/getting-started/installation/) and run these commands from the project folder.

```sh
uv sync --locked
if [ ! -e .env ]; then (umask 077 && cp .env.example .env); fi
```

The project uses Python 3.13. After an update, run `uv sync --locked` once to install the pinned Deep Agents SDK. The `uv.lock` file records the package versions. Running `.venv/bin/python` selects this environment directly.

## 2. Save your keys locally

### Exa search

Create a key in the [Exa dashboard](https://dashboard.exa.ai/api-keys) and open the project’s hidden `.env` file with `open -e .env` on macOS. Keep existing model settings and add the two lines below. Put your key after the second equals sign. Keep the file private.

```dotenv
SEARCH_PROVIDER=exa
EXA_API_KEY=
```

Open **New research → Search provider** and check that **Exa** is selected. For a first run, select **Quick Scan** and lower **Maximum Exa searches** to three. This limits retrieval and can leave evidence gaps. In **Run activity**, check the search count and the number of Exa cost estimates received.

Leave `SEARCH_PROVIDER` blank to use the first available key in this order — Exa, Tavily, Context.dev. To pin Tavily, set `SEARCH_PROVIDER=tavily` and add a [Tavily key](https://app.tavily.com/) as `TAVILY_API_KEY`. The panel overrides the default for a submitted run. Missing keys or service errors never trigger a switch. All three search providers use the same checks for public links, official domains, dates and citations.

For a positive spending limit, enter your highest [Exa rate](https://exa.ai/docs/admin/pricing) for an auto search with highlights and up to ten results. Each attempt reserves that amount. If Exa reports a higher estimate, MarketLens counts the higher amount and stops new requests. With no rate or limit, a missing receipt leaves the total estimate unavailable. The search count and any partial estimates remain visible. Check your account for actual charges.

### Context.dev search and page reads

Add `CONTEXT_DEV_API_KEY` to the local `.env` and select **New research → Search provider → Context.dev**. To make it the default, set `SEARCH_PROVIDER=context`. No other search key is required. Keep the existing model provider if you use one.

MarketLens requests [web search highlights](https://docs.context.dev/search/web) and dated news. **Scrape up to 2 relevant public pages** is off by default. When checked, MarketLens can send selected HTTPS result URLs to the [Markdown scraper](https://docs.context.dev/api-reference/web-scraping/scrape). It excludes query strings, private addresses and credential-bearing links. Model-assisted paths may share the selected excerpts with the configured model. Scraping grants no direct browsing tool to a model.

Each search or page read counts as one request, including failed attempts. A [standard search with highlights](https://docs.context.dev/account/credits) for up to ten results can cost two credits. A basic Markdown read costs one credit. Burst Mode can double the cost for requests over the normal concurrency limit. For a spending limit, enter a conservative **USD per Context.dev credit** rate that covers your plan and any premium. A receipt above the reserved credit count stops new requests on capped runs. Outstanding calls may still complete. Use **Run activity** for attempts and reported credits. Check the provider account for final charges.

### Model accounts

For model calls choose one account. Use [OpenRouter keys](https://openrouter.ai/settings/keys) for OpenRouter credits or [OpenAI API keys](https://platform.openai.com/api-keys) for direct billing. Save keys locally and exclude them from screenshots, logs and shared archives. Nonempty environment variables take precedence over the file.

For OpenRouter, set these entries. The final line is optional.

```dotenv
LLM_PROVIDER=openrouter
OPENROUTER_API_KEY=
OPENROUTER_MODEL=openai/gpt-4.1-mini
```

For direct OpenAI, select `LLM_PROVIDER=openai` and set `OPENAI_API_KEY`. This is the default for older installations. A manual choice in **New research** overrides the configured provider for the submitted run. No automatic switch between billing accounts occurs. Changing model or provider prevents reuse of a completed briefing. Switching models can reuse fresh evidence from the same search account. Switching search providers starts a separate cache.

### Connection checks

| Command after `.venv/bin/python check_connections.py` | Effect |
|---|---|
| `config` | Local check of both selected providers and their keys. Quick Scan works without a model key. No network. |
| `context` | One potentially billable search for Asana alternatives using the Context.dev key. |
| `context-scrape` | One potentially billable Markdown read of the public Asana pricing page. Only this explicit command requests a scrape. |
| `openrouter-auth` | One authenticated [key metadata lookup](https://openrouter.ai/docs/api/reference/limits). Prints no account details. No generation or search. |
| `openrouter` | One paid model request capped at 32 output tokens, with no search. |
| `all` or no argument | Generate a model reply using the configured account and request one search using the selected provider. Both can incur charges. |

Authentication cannot establish model availability, output quality, remaining purchasing power or actual inference costs. **Run live research** is separate from these checks.

### OpenRouter spending controls

In **New research**, set the search limit for the selected provider between 3 and the selected maximum of 8 for Quick, 15 for Standard or 25 for Deep. This includes discovery, optional follow-up and any Context.dev page reads. Auto uses its chosen ceiling. Open **Time and spending limits** to adjust the deadline or spending limit. To cap spending, enter a USD limit and the highest applicable price per Context.dev credit, Exa search or basic Tavily search. Zero permits cached searches only. A blank limit leaves the request-count and model price ceilings in force. The current [routing controls](https://openrouter.ai/docs/guides/routing/provider-selection) require compatible parameters, disable provider fallback and set maximum token prices and a zero extra per-request fee.

| Preset | Input USD per million | Output USD per million | Standard hold per request | Deep hold per request |
|---|---:|---:|---:|---:|
| [GPT-4.1 Mini](https://openrouter.ai/openai/gpt-4.1-mini) | 0.40 | 1.60 | $0.421920 | $0.422560 |
| [GPT-4.1 Nano](https://openrouter.ai/openai/gpt-4.1-nano) | 0.10 | 0.40 | $0.105480 | $0.105640 |

These are application ceilings. Each hold covers an input upper bound of 1,050,000 tokens plus the output limit. The local hold is temporary budget headroom. It does not debit the provider account. A $0.10 limit prevents model dispatch even before search charges. Allow headroom for search attempts and concurrent requests. Endpoints above the price limits can be unavailable. Provider prices and plan terms can change.

The run ledger uses the greater of the token estimate at the preset ceilings and the returned cost for each confirmed model call. Unconfirmed requests retain their reservation. The briefing displays the reported model cost separately only when every call supplies a valid receipt. Check the OpenRouter activity page for actual charges. Search is billed separately. Use a dedicated key with a provider-side limit for account protection.

The compatible LangChain client uses the fixed OpenRouter Chat Completions endpoint. Model-assisted runs send selected excerpts and buyer scope to OpenRouter and an upstream provider. Use public inputs. The internal depth ID `openai` still denotes Standard Research for compatibility. In live reports, the selected provider and model appear under `usage.metrics.policy.model_route`. Check the actual call count to see whether Auto needed the model.

## 3. Check direct OpenAI if selected

First check whether the key can [look up the model](https://developers.openai.com/api/reference/resources/models/methods/retrieve). This sends no prompt and does not generate text.

```sh
.venv/bin/python check_connections.py openai-auth
```

Next, verify that the model can generate a reply.

```sh
.venv/bin/python check_connections.py openai
```

The script makes one [Responses API](https://developers.openai.com/api/docs/quickstart) request to [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini), asks for `OK`, sets `store=False` and caps output at 32 tokens. A successful result reads `[PASS] OpenAI — The model replied OK.` You can set `OPENAI_MODEL` in `.env` to another available Responses model.

## 4. Check the search provider

Use `.venv/bin/python check_connections.py config` for an offline check of the active account settings. For a live Context.dev check, append `context` or `context-scrape` in place of `config`. Each command sends only the selected request and can use credits.

For Exa, the following optional command makes one [Exa Search](https://exa.ai/docs/reference/search) request for Asana alternatives. It requests one result with highlights, requires a usable public link and excerpt, and makes no model calls. The search can incur charges.

```sh
.venv/bin/python check_connections.py exa
```

For Tavily, use the following command instead.

```sh
.venv/bin/python check_connections.py tavily
```

The script runs one [basic search](https://docs.tavily.com/documentation/api-reference/endpoint/search) about Asana alternatives. A pass requires a web link and a nonempty excerpt. The output lists source domains. Search results still need review before they can support a competitor ranking.

## 5. Interpret the results

| Status | Action |
|---|---|
| `[PASS]` | The provider returned the expected result. |
| `[MISSING]` | Save the named key in `.env`. Check that TextEdit did not add `.txt`. |
| `[FAIL]` | Read the short error, check access or usage limits, then rerun only that provider. |

If model lookup passes but generation returns `insufficient_quota`, check the [API billing overview](https://platform.openai.com/settings/organization/billing/overview) and [usage limits](https://platform.openai.com/settings/organization/limits) for the organization that owns your key. [ChatGPT subscriptions and API billing are separate](https://help.openai.com/en/articles/9039756-managing-billing-for-chatgpt-and-the-api-platform). Once quota is available, rerun only `openai`.

Both checks use API credits. To run them together, use `.venv/bin/python check_connections.py`. The script tries both independently and exits successfully only if both pass.

For a limited [public Tavily test](https://docs.tavily.com/documentation/keyless), use `.venv/bin/python check_connections.py tavily-keyless`. This skips your account key entirely and may reach a separate rate limit.

### Offline tests

```sh
.venv/bin/python -m unittest discover -s tests -v
```

These tests exercise the real Deep Agents, LangChain and LangGraph libraries with local replies, including missing credentials and quota failures. They use no API credits and cannot verify live account access.

After authorization, use the generation command for the selected account. For a bounded live comparison, keep **Auto**, use its default **Standard Research** ceiling, select **Strategic decision** and **Detailed recommendations**, and leave follow-up off. This permits up to 15 searches and two model requests. Check the actual decision, facts and activity. Auto may stop early if the evidence does not support a model comparison.

A manual **Deep Research** run allows up to 25 searches and 36 model calls. Review those limits separately before testing it. Model charges depend on token usage.
