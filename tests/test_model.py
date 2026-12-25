"""Exercise LangChain and the OpenAI SDK over a simulated HTTP connection."""

import json
import unittest
from unittest.mock import patch

import httpx
from langchain_openai import ChatOpenAI

from marketlens.analysis import ModelAnalyst
from marketlens.models import Candidate, Profile, ResearchRequest, Source


class StructuredOutputTest(unittest.TestCase):
    def test_responses_adapter_without_api_credits(self):
        requests = []
        feature = "Manage tasks with a calendar view."

        def reply(request):
            self.assertEqual(request.url.path, "/v1/responses")
            data = json.loads(request.content)
            requests.append(data)
            fmt = data["text"]["format"]
            self.assertTrue(fmt["strict"])
            self.assertFalse(data["store"])
            self.assertEqual(fmt["type"], "json_schema")
            if fmt["name"] == "Selections":
                output = {
                    "pricing": None,
                    "features": [{"source_id": "f", "passage": feature}],
                    "positioning": None,
                    "news": [],
                }
            else:
                output = {
                    "lead": "Test",
                    "baseline_feature_id": "b",
                    "rival_feature_id": "f",
                    "news_id": None,
                }
            return httpx.Response(
                200,
                json={
                    "id": "resp_mock",
                    "object": "response",
                    "created_at": 1,
                    "status": "completed",
                    "model": data["model"],
                    "error": None,
                    "output": [
                        {
                            "id": "msg_mock",
                            "type": "message",
                            "role": "assistant",
                            "status": "completed",
                            "content": [
                                {"type": "output_text", "text": json.dumps(output), "annotations": []}
                            ],
                        }
                    ],
                },
            )

        pick = Candidate(name="Test", reason="Similar features", source_ids=["d"])
        sources = [
            Source(
                id="f", title="Features", url="https://example.org/features", kind="features", excerpt=feature
            )
        ]
        with (
            httpx.Client(transport=httpx.MockTransport(reply)) as client,
            patch(
                "langchain_openai.ChatOpenAI", side_effect=lambda **kw: ChatOpenAI(http_client=client, **kw)
            ),
        ):
            analyst = ModelAnalyst("offline-test-only", "gpt-5.4-mini")
            profile = analyst.analyze(pick, sources, ResearchRequest())
            result = analyst.conclude(
                ResearchRequest(), Profile(candidate=Candidate(name="Asana", reason="Target")), [profile]
            )
        self.assertEqual(len(requests), 2)
        self.assertEqual(profile.features[0].text, feature)
        self.assertEqual(result.lead, "Test")
        self.assertEqual(result.rival_feature_id, "f")
