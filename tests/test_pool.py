"""Unit tests for free_llm_pool. The HTTP layer is always mocked."""

from __future__ import annotations

import io
import json
import unittest
import urllib.error
from contextlib import redirect_stderr, redirect_stdout
from unittest import mock

from free_llm_pool import (
    AllProvidersFailedError,
    NoProviderConfiguredError,
    Pool,
    TransportError,
    UnknownProviderError,
)
from free_llm_pool.cli import main as cli_main
from free_llm_pool.providers import PROVIDER_PRESETS


def ok_response(text: str) -> dict:
    return {"choices": [{"message": {"role": "assistant", "content": text}}]}


class FakeTransport:
    """Records calls and replays a scripted list of outcomes.

    Each outcome is either a response dict (returned) or an exception
    instance (raised). The provider is identified by the request URL.
    """

    def __init__(self, outcomes: list) -> None:
        self.outcomes = list(outcomes)
        self.calls: list[dict] = []

    def __call__(self, url, headers, payload, timeout):
        self.calls.append(
            {"url": url, "headers": headers, "payload": payload, "timeout": timeout}
        )
        if not self.outcomes:
            raise AssertionError(f"unexpected extra call to {url}")
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome

    @property
    def called_urls(self) -> list[str]:
        return [c["url"] for c in self.calls]


ALL_KEYS_ENV = {
    "ZHIPU_API_KEY": "test-zhipu-key",
    "SILICONFLOW_API_KEY": "test-siliconflow-key",
    "GROQ_API_KEY": "test-groq-key",
    "DEEPSEEK_API_KEY": "test-deepseek-key",
}


class PresetTest(unittest.TestCase):
    def test_presets_are_exact(self):
        expected = [
            ("zhipu", "https://open.bigmodel.cn/api/paas/v4",
             "glm-4-flash", "ZHIPU_API_KEY"),
            ("siliconflow", "https://api.siliconflow.cn/v1",
             "Qwen/Qwen3-8B", "SILICONFLOW_API_KEY"),
            ("groq", "https://api.groq.com/openai/v1",
             "openai/gpt-oss-120b", "GROQ_API_KEY"),
            ("deepseek", "https://api.deepseek.com/v1",
             "deepseek-chat", "DEEPSEEK_API_KEY"),
        ]
        actual = [
            (p.name, p.base_url, p.default_model, p.env_var)
            for p in PROVIDER_PRESETS
        ]
        self.assertEqual(actual, expected)


class RoutingTest(unittest.TestCase):
    def test_priority_order_and_first_success_wins(self):
        transport = FakeTransport([ok_response("你好")])
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        self.assertEqual(
            pool.provider_names, ["zhipu", "siliconflow", "groq", "deepseek"]
        )
        self.assertEqual(pool.chat("hi"), "你好")
        # Only the highest-priority provider was called.
        self.assertEqual(
            transport.called_urls,
            ["https://open.bigmodel.cn/api/paas/v4/chat/completions"],
        )
        self.assertEqual(transport.calls[0]["payload"]["model"], "glm-4-flash")
        self.assertEqual(
            transport.calls[0]["headers"]["Authorization"],
            "Bearer test-zhipu-key",
        )

    def test_unconfigured_providers_are_skipped(self):
        transport = FakeTransport([ok_response("ok")])
        pool = Pool(env={"GROQ_API_KEY": "k"}, transport=transport)
        self.assertEqual(pool.provider_names, ["groq"])
        pool.chat("hi")
        self.assertEqual(
            transport.called_urls,
            ["https://api.groq.com/openai/v1/chat/completions"],
        )
        self.assertEqual(
            transport.calls[0]["payload"]["model"], "openai/gpt-oss-120b"
        )

    def test_429_fails_over_to_next_provider(self):
        transport = FakeTransport(
            [TransportError("HTTP 429: rate limited", status=429),
             ok_response("second")]
        )
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        result = pool.chat_result("hi")
        self.assertEqual(result.content, "second")
        self.assertEqual(result.provider, "siliconflow")
        self.assertEqual(len(transport.calls), 2)

    def test_5xx_fails_over_to_next_provider(self):
        transport = FakeTransport(
            [TransportError("HTTP 503: unavailable", status=503),
             TransportError("HTTP 500: boom", status=500),
             ok_response("third")]
        )
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        result = pool.chat_result("hi")
        self.assertEqual(result.content, "third")
        self.assertEqual(result.provider, "groq")
        self.assertEqual(len(transport.calls), 3)

    def test_timeout_fails_over_to_next_provider(self):
        transport = FakeTransport([TimeoutError(), ok_response("after timeout")])
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        self.assertEqual(pool.chat("hi"), "after timeout")
        self.assertEqual(len(transport.calls), 2)

    def test_all_providers_failed_aggregates_errors(self):
        transport = FakeTransport(
            [TransportError("HTTP 429: rate limited", status=429),
             TransportError("HTTP 503: unavailable", status=503),
             TimeoutError(),
             TransportError("network error: refused")]
        )
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        with self.assertRaises(AllProvidersFailedError) as ctx:
            pool.chat("hi")
        message = str(ctx.exception)
        for name in ("zhipu", "siliconflow", "groq", "deepseek"):
            self.assertIn(name, message)
        self.assertIn("429", message)
        self.assertIn("503", message)
        self.assertIn("timed out", message)
        self.assertEqual(len(ctx.exception.failures), 4)
        self.assertEqual(len(transport.calls), 4)

    def test_malformed_response_fails_over(self):
        transport = FakeTransport([{"unexpected": True}, ok_response("recovered")])
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        self.assertEqual(pool.chat("hi"), "recovered")

    def test_no_key_configured_gives_clear_hint(self):
        pool = Pool(env={}, transport=FakeTransport([]))
        with self.assertRaises(NoProviderConfiguredError) as ctx:
            pool.chat("hi")
        message = str(ctx.exception)
        for env_var in ALL_KEYS_ENV:
            self.assertIn(env_var, message)

    def test_blank_key_counts_as_unconfigured(self):
        pool = Pool(env={"ZHIPU_API_KEY": "  "}, transport=FakeTransport([]))
        self.assertEqual(pool.provider_names, [])


class SelectionAndOptionsTest(unittest.TestCase):
    def test_provider_selection(self):
        transport = FakeTransport([ok_response("from deepseek")])
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        result = pool.chat_result("hi", provider="deepseek")
        self.assertEqual(result.provider, "deepseek")
        self.assertEqual(
            transport.called_urls,
            ["https://api.deepseek.com/v1/chat/completions"],
        )

    def test_unknown_provider(self):
        pool = Pool(env=ALL_KEYS_ENV, transport=FakeTransport([]))
        with self.assertRaises(UnknownProviderError):
            pool.chat("hi", provider="nope")

    def test_unconfigured_provider_names_its_env_var(self):
        pool = Pool(env={"GROQ_API_KEY": "k"}, transport=FakeTransport([]))
        with self.assertRaises(NoProviderConfiguredError) as ctx:
            pool.chat("hi", provider="zhipu")
        self.assertIn("ZHIPU_API_KEY", str(ctx.exception))

    def test_model_override_and_system_prompt(self):
        transport = FakeTransport([ok_response("ok")])
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        pool.chat("问题", system="你是助手", model="custom-model", temperature=0.2)
        payload = transport.calls[0]["payload"]
        self.assertEqual(payload["model"], "custom-model")
        self.assertEqual(payload["temperature"], 0.2)
        self.assertEqual(
            payload["messages"],
            [
                {"role": "system", "content": "你是助手"},
                {"role": "user", "content": "问题"},
            ],
        )

    def test_per_provider_timeout_from_env(self):
        env = dict(ALL_KEYS_ENV)
        env["FREE_LLM_POOL_TIMEOUT"] = "10"
        env["FREE_LLM_POOL_GROQ_TIMEOUT"] = "3"
        transport = FakeTransport(
            [TransportError("HTTP 429", status=429),
             TransportError("HTTP 429", status=429),
             ok_response("ok")]
        )
        pool = Pool(env=env, transport=transport)
        pool.chat("hi")
        self.assertEqual([c["timeout"] for c in transport.calls], [10.0, 10.0, 3.0])

    def test_timeout_argument_overrides_config(self):
        transport = FakeTransport([ok_response("ok")])
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        pool.chat("hi", timeout=7)
        self.assertEqual(transport.calls[0]["timeout"], 7)


class UrllibTransportTest(unittest.TestCase):
    """The real urllib transport, with urlopen mocked out."""

    def test_request_shape_and_response_parsing(self):
        body = json.dumps(ok_response("真实解析")).encode("utf-8")
        fake_response = io.BytesIO(body)
        fake_response.__enter__ = lambda s: s
        fake_response.__exit__ = lambda s, *a: False
        with mock.patch(
            "free_llm_pool.pool.urllib.request.urlopen",
            return_value=fake_response,
        ) as urlopen:
            pool = Pool(env={"ZHIPU_API_KEY": "test-key"})
            self.assertEqual(pool.chat("hi"), "真实解析")
        request = urlopen.call_args.args[0]
        self.assertEqual(
            request.full_url,
            "https://open.bigmodel.cn/api/paas/v4/chat/completions",
        )
        self.assertEqual(request.get_header("Authorization"), "Bearer test-key")
        sent = json.loads(request.data.decode("utf-8"))
        self.assertEqual(sent["model"], "glm-4-flash")
        self.assertEqual(urlopen.call_args.kwargs["timeout"], 30.0)

    def test_http_error_status_is_preserved(self):
        error = urllib.error.HTTPError(
            url="https://example.invalid",
            code=429,
            msg="Too Many Requests",
            hdrs=None,
            fp=io.BytesIO(b"rate limited"),
        )
        with mock.patch(
            "free_llm_pool.pool.urllib.request.urlopen", side_effect=error
        ):
            pool = Pool(env={"ZHIPU_API_KEY": "k", "GROQ_API_KEY": "k"})
            with self.assertRaises(AllProvidersFailedError) as ctx:
                pool.chat("hi")
        self.assertIn("HTTP 429", str(ctx.exception))
        self.assertIn("rate limited", str(ctx.exception))


class CliTest(unittest.TestCase):
    def test_cli_argument_prompt(self):
        transport = FakeTransport([ok_response("cli answer")])
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        out = io.StringIO()
        with redirect_stdout(out):
            code = cli_main(["--provider", "groq", "你好"], pool=pool)
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), "cli answer")
        self.assertEqual(
            transport.called_urls,
            ["https://api.groq.com/openai/v1/chat/completions"],
        )

    def test_cli_reads_prompt_from_stdin(self):
        transport = FakeTransport([ok_response("stdin answer")])
        pool = Pool(env=ALL_KEYS_ENV, transport=transport)
        out = io.StringIO()
        with mock.patch("sys.stdin", io.StringIO("来自 stdin 的问题\n")):
            with redirect_stdout(out):
                code = cli_main([], pool=pool)
        self.assertEqual(code, 0)
        self.assertEqual(out.getvalue().strip(), "stdin answer")
        self.assertEqual(
            transport.calls[0]["payload"]["messages"][0]["content"],
            "来自 stdin 的问题",
        )

    def test_cli_no_key_reports_error(self):
        pool = Pool(env={}, transport=FakeTransport([]))
        err = io.StringIO()
        with redirect_stderr(err):
            code = cli_main(["你好"], pool=pool)
        self.assertEqual(code, 1)
        self.assertIn("ZHIPU_API_KEY", err.getvalue())


if __name__ == "__main__":
    unittest.main()
