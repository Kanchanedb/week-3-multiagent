# Setup and connection checks

Try **Replay Auto** and **Replay Deep Agents** without keys. New research uses Tavily. Auto defaults to a Standard Research ceiling and may send verified excerpts and the scope to OpenAI for one comparison. Set the ceiling to **Quick Scan** for zero model calls. Model-assisted paths require a funded OpenAI API key. Auto can retain checked Tavily results when that key is unavailable.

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

1. Create a key in the [OpenAI API dashboard](https://platform.openai.com/api-keys). Check that your project has API access and available credits.
2. Create a key in the [Tavily dashboard](https://app.tavily.com/).
3. Open the hidden configuration file in TextEdit with `open -e .env`.
4. Paste each value after its matching equals sign. Save with **⌘S** and close the file.

```dotenv
OPENAI_API_KEY=
TAVILY_API_KEY=
```

Keep the file named `.env`. Leave `.env.example` blank. Git ignores `.env`, but a manually created ZIP may include it. Exclude your keys from screenshots, recordings and archives. A nonempty environment variable in Terminal takes precedence over the corresponding file entry.

## 3. Check OpenAI

First check whether the key can [look up the model](https://developers.openai.com/api/reference/resources/models/methods/retrieve). This sends no prompt and does not generate text.

```sh
.venv/bin/python check_connections.py openai-auth
```

Next, verify that the model can generate a reply.

```sh
.venv/bin/python check_connections.py openai
```

The script makes one [Responses API](https://developers.openai.com/api/docs/quickstart) request to [GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini), asks for `OK`, sets `store=False` and caps output at 32 tokens. A successful result reads `[PASS] OpenAI — The model replied OK.` You can set `OPENAI_MODEL` in `.env` to another available Responses model.

## 4. Check Tavily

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

After funding, check generation once with the OpenAI command above. For a bounded live comparison, keep **Auto**, use its default **Standard Research** ceiling, select **Strategic decision** and **Detailed recommendations**, and leave follow-up off. This permits up to 14 searches and one OpenAI request. Check the actual decision, facts and activity. Auto may stop early if the evidence does not support a model comparison.

A manual **Deep Research** run without follow-up allows up to 14 searches and 36 model calls. Review those limits separately before testing it. Model charges depend on token usage.
