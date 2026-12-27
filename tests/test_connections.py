"""Offline checks. No API keys or network requests required."""

import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

import httpx

import check_connections as checks


class ConnectionTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict("os.environ", {}, clear=True))
        self.config = {"OPENAI_API_KEY": "fake-one", "TAVILY_API_KEY": "fake-two"}
        self.enterContext(patch.object(checks, "dotenv_values", return_value=self.config))
        self.openai = self.enterContext(patch.object(checks.openai, "OpenAI"))
        self.tavily = self.enterContext(patch.object(checks, "TavilyClient"))
        self.exa = self.enterContext(patch.object(checks, "ExaClient"))
        self.exa_search = self.exa.return_value.__enter__.return_value.search
        self.exa_search.return_value = {
            "results": [{"url": "https://private.example/compare", "content": "private excerpt"}]
        }
        self.context = self.enterContext(patch.object(checks, "ContextClient"))
        self.context_client = self.context.return_value.__enter__.return_value
        self.context_client.search.return_value = self.exa_search.return_value
        self.context_client.scrape.return_value = {
            "results": [{"url": checks.CONTEXT_PAGE, "content": "private page content"}]
        }
        self.generate = self.openai.return_value.__enter__.return_value.responses.create
        self.generate.return_value = SimpleNamespace(status="completed", output_text="OK")
        self.search = self.tavily.return_value.__enter__.return_value.search
        self.search.return_value = {"results": [{"url": "https://example.org/compare", "content": "Excerpt"}]}

    def run_check(self, *args):
        with redirect_stdout(io.StringIO()) as captured:
            code = checks.main(list(args))
        return code, captured.getvalue()

    def test_both_valid(self):
        code, output = self.run_check()
        self.assertEqual(code, 0)
        self.assertEqual(output.count("[PASS]"), 2)
        self.assertIn("example.org", output)
        self.assertFalse(self.generate.call_args.kwargs["store"])
        self.tavily.assert_called_once_with(api_key="fake-two")

    def test_missing_keys_skip_both_clients(self):
        self.config.clear()
        code, output = self.run_check()
        self.assertEqual(code, 1)
        self.assertEqual(output.count("[MISSING]"), 2)
        self.openai.assert_not_called()
        self.tavily.assert_not_called()

    def test_explicit_exa_check_uses_only_one_search(self):
        self.config.update(SEARCH_PROVIDER="tavily", EXA_API_KEY="fake-exa")
        code, output = self.run_check("exa")
        self.assertEqual(code, 0)
        self.assertIn("may incur charges", output)
        self.assertIn("[PASS] Exa", output)
        self.assertNotIn("private", output)
        self.assertNotIn("fake-exa", output)
        self.exa.assert_called_once_with(api_key="fake-exa")
        self.exa_search.assert_called_once_with(
            query=checks.QUERY, max_results=1, topic="general", timeout=10
        )
        self.openai.assert_not_called()
        self.tavily.assert_not_called()

    def test_context_config_is_offline_and_all_only_searches(self):
        self.config.update(SEARCH_PROVIDER="context", CONTEXT_DEV_API_KEY="fake-context")
        code, output = self.run_check("config")
        self.assertEqual(code, 0)
        self.assertIn("Context.dev", output)
        self.assertIn("CONTEXT_DEV_API_KEY is set", output)
        self.assertNotIn("fake-context", output)
        self.context.assert_not_called()
        self.openai.assert_not_called()
        code, output = self.run_check("all")
        self.assertEqual(code, 0)
        self.assertIn("[PASS] Context.dev", output)
        self.assertNotIn("private", output)
        self.generate.assert_called_once()
        self.context_client.search.assert_called_once()
        self.context_client.scrape.assert_not_called()
        self.exa.assert_not_called()
        self.tavily.assert_not_called()

    def test_context_probes_are_separate_single_requests(self):
        self.config.update(SEARCH_PROVIDER="tavily", CONTEXT_DEV_API_KEY="fake-context")
        for service in ("context", "context-scrape"):
            code, output = self.run_check(service)
            self.assertEqual(code, 0)
            self.assertIn("may incur charges", output)
            self.assertIn("[PASS] Context.dev", output)
            self.assertNotIn("private", output)
            self.assertNotIn("fake-context", output)
            self.context.assert_called_once_with(api_key="fake-context")
            if service == "context":
                self.context_client.search.assert_called_once_with(
                    query=checks.QUERY, max_results=1, topic="general", timeout=10
                )
                self.context_client.scrape.assert_not_called()
            else:
                self.assertIn("https://asana.com/pricing", output)
                self.context_client.scrape.assert_called_once_with(
                    url="https://asana.com/pricing", timeout=20
                )
                self.context_client.search.assert_not_called()
            self.context.reset_mock()
        self.openai.assert_not_called()
        self.exa.assert_not_called()
        self.tavily.assert_not_called()

    def test_context_requires_the_configured_key_and_screens_results(self):
        self.config.update(SEARCH_PROVIDER="context", CONTEXT_API_KEY="wrong-key")
        for service in ("config", "context", "context-scrape"):
            code, output = self.run_check(service)
            self.assertEqual(code, 1)
            self.assertIn("CONTEXT_DEV_API_KEY", output)
        self.context.assert_not_called()
        self.config["CONTEXT_DEV_API_KEY"] = "fake-context"
        for service, response in (
            ("context", {"url": "http://127.0.0.1/", "content": "private page"}),
            ("context-scrape", {"url": "https://example.org/", "content": "other page"}),
            ("context-scrape", {"url": checks.CONTEXT_PAGE, "content": "fake-context"}),
            ("context-scrape", {"url": checks.CONTEXT_PAGE, "content": " "}),
        ):
            self.context_client.search.return_value = self.context_client.scrape.return_value = {
                "results": [response]
            }
            code, output = self.run_check(service)
            self.assertEqual(code, 1)
            self.assertIn("no usable", output)
            self.assertNotIn("fake-context", output)
        self.tavily.assert_not_called()

    def test_context_errors_are_sanitized_and_do_not_fall_back(self):
        self.config["CONTEXT_DEV_API_KEY"] = "fake-context"
        for status, hint in (
            (401, "CONTEXT_DEV_API_KEY"),
            (402, "credits"),
            (403, "permissions"),
            (429, "rate limit"),
            (500, "500"),
        ):
            with self.subTest(status=status):
                self.context_client.scrape.side_effect = httpx.HTTPStatusError(
                    "private fake-context",
                    request=httpx.Request("POST", "https://example.org"),
                    response=httpx.Response(status, text="private"),
                )
                code, output = self.run_check("context-scrape")
                self.assertEqual(code, 1)
                self.assertIn("[FAIL] Context.dev", output)
                self.assertIn(hint, output)
                for detail in ("private", "fake-context", "OpenRouter"):
                    self.assertNotIn(detail, output)
        self.context_client.search.assert_not_called()
        self.exa.assert_not_called()
        self.tavily.assert_not_called()

    def test_config_and_default_use_selected_search_provider(self):
        self.config["EXA_API_KEY"] = "fake-exa"
        code, output = self.run_check("config")
        self.assertEqual(code, 0)
        self.assertIn("EXA_API_KEY is set", output)
        self.assertNotIn("TAVILY_API_KEY", output)
        self.assertNotIn("fake-exa", output)
        self.openai.assert_not_called()
        self.exa.assert_not_called()
        code, output = self.run_check()
        self.assertEqual(code, 0)
        self.assertIn("[PASS] OpenAI", output)
        self.assertIn("[PASS] Exa", output)
        self.exa_search.assert_called_once()
        self.tavily.assert_not_called()
        self.config["SEARCH_PROVIDER"] = "tavily"
        code, output = self.run_check("config")
        self.assertEqual(code, 0)
        self.assertIn("TAVILY_API_KEY is set", output)
        self.assertNotIn("EXA_API_KEY", output)

    def test_invalid_search_config_stops_before_any_live_call(self):
        self.config.update(SEARCH_PROVIDER="invalid")
        code, output = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("SEARCH_PROVIDER", output)
        self.openai.assert_not_called()
        self.exa.assert_not_called()
        self.tavily.assert_not_called()

    def test_exa_requires_its_own_key_and_usable_excerpts(self):
        self.config.update(SEARCH_PROVIDER="exa")
        for service in ("config", "exa"):
            code, output = self.run_check(service)
            self.assertEqual(code, 1)
            self.assertIn("EXA_API_KEY", output)
        self.exa.assert_not_called()
        self.config["EXA_API_KEY"] = "fake-exa"
        self.exa_search.return_value = {"results": [{"url": "https://example.org", "content": " "}]}
        code, output = self.run_check("exa")
        self.assertEqual(code, 1)
        self.assertIn("no usable links", output)
        self.tavily.assert_not_called()
        self.openai.assert_not_called()

    def test_exa_probe_rejects_private_and_key_reflecting_results(self):
        self.config["EXA_API_KEY"] = "fake-exa-key"
        self.exa_search.return_value = {
            "results": [
                {"url": "http://127.0.0.1/", "content": "Private page"},
                {"url": "https://guide.test/", "content": "fake-exa-key"},
            ]
        }
        code, output = self.run_check("exa")
        self.assertEqual(code, 1)
        self.assertIn("no usable links", output)
        self.assertNotIn("fake-exa-key", output)

    def test_exa_failure_is_private_and_never_falls_back(self):
        self.config["EXA_API_KEY"] = "fake-exa"
        for status, hint in ((401, "EXA_API_KEY"), (402, "credits"), (429, "rate limit"), (500, "500")):
            with self.subTest(status=status):
                self.exa_search.side_effect = httpx.HTTPStatusError(
                    "private fake-exa",
                    request=httpx.Request("POST", "https://example.org"),
                    response=httpx.Response(status),
                )
                code, output = self.run_check("exa")
                self.assertEqual(code, 1)
                self.assertIn("[FAIL] Exa", output)
                self.assertIn(hint, output)
                self.assertNotIn("fake-exa", output)
                self.assertNotIn("OpenRouter", output)
        self.tavily.assert_not_called()
        self.openai.assert_not_called()

    def test_failure_is_private_and_does_not_block_other_service(self):
        self.generate.side_effect = RuntimeError("Rejected secret fake-one")
        code, output = self.run_check()
        self.assertEqual(code, 1)
        self.assertIn("[FAIL] OpenAI", output)
        self.assertIn("[PASS] Tavily", output)
        self.assertNotIn("fake-one", output)

    def test_incomplete_response_fails(self):
        self.generate.return_value.status = "incomplete"
        self.assertEqual(self.run_check("openai")[0], 1)
        self.tavily.assert_not_called()

    def test_model_lookup_skips_generation(self):
        retrieve = self.openai.return_value.__enter__.return_value.models.retrieve
        retrieve.return_value.id = checks.DEFAULT_MODEL
        code, output = self.run_check("openai-auth")
        self.assertEqual(code, 0)
        self.assertIn("Authenticated model lookup", output)
        self.generate.assert_not_called()
        self.tavily.assert_not_called()

    def test_quota_error_is_distinct_from_rate_limit(self):
        from unittest.mock import Mock

        for code in ("insufficient_quota", "rate_limit_exceeded", "project_spend_limit_exceeded"):
            error = checks.openai.RateLimitError(
                "private response",
                response=Mock(status_code=429),
                body={"code": code, "type": "insufficient_quota"},
            )
            self.assertIn(code, checks.explain_error(error))
            self.assertNotIn("private response", checks.explain_error(error))

    def test_search_needs_evidence(self):
        self.search.return_value = {"results": [{"url": "https://example.org/"}]}
        self.assertEqual(self.run_check("tavily")[0], 1)
        self.openai.assert_not_called()

    def test_keyless_search_does_not_use_saved_key(self):
        code, output = self.run_check("tavily-keyless")
        self.assertEqual(code, 0)
        self.tavily.assert_called_once_with(api_key="")
        self.assertIn("(keyless)", output)
        self.openai.assert_not_called()

    def test_invalid_key_does_not_fall_back_to_public_search(self):
        self.search.side_effect = checks.errors.InvalidAPIKeyError("fake-two")
        code, output = self.run_check("tavily")
        self.assertEqual(code, 1)
        self.assertIn("Key rejected", output)
        self.assertNotIn("fake-two", output)
        self.search.assert_called_once()
