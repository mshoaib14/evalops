import json

import httpx
import pytest

from evalops.adapters.http import HttpApplication, HttpApplicationConfig
from evalops.adapters.paths import extract, render_template
from evalops.adapters.python import is_allowed, load_target
from evalops.core.errors import ApplicationCallError, CallTimeoutError, InvalidInputError
from evalops.core.secrets import SecretResolver
from tests.helpers import case


def test_paths_and_templates() -> None:
    data = {"data": {"items": [{"id": "a"}, {"id": "b"}]}}
    assert extract(data, "data.items[1].id") == "b"
    rendered = render_template({"q": "{{input.question}}", "raw": "{{input}}"}, {"input": {"question": "hi"}})
    assert rendered == {"q": "hi", "raw": {"question": "hi"}}


def test_credentials_are_refused_in_plain_headers() -> None:
    with pytest.raises(ValueError, match="auth"):
        HttpApplicationConfig(url="https://app.example.com", headers={"Authorization": "Bearer x"})


def application(handler: httpx.MockTransport, **config: object) -> HttpApplication:
    settings = HttpApplicationConfig.model_validate({"url": "https://app.example.com/ask", **config})
    return HttpApplication(settings, httpx.AsyncClient(transport=handler), SecretResolver("EVALOPS_SECRET_"))


async def test_request_carries_correlation_id_secret_and_rendered_body(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EVALOPS_SECRET_APP_TOKEN", "token-value")
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        reply = {"result": {"text": "30 days", "docs": [{"id": "retention", "score": 0.9}]}}
        return httpx.Response(200, json=reply)

    app = application(
        httpx.MockTransport(handler),
        auth={"secret": "APP_TOKEN"},
        body={"question": "{{input.question}}"},
        response={"answer": "result.text", "retrieved": "result.docs"},
    )
    output = await app.invoke(case(), "eo-123")
    assert seen[0].headers["x-correlation-id"] == "eo-123"
    assert seen[0].headers["authorization"] == "Bearer token-value"
    assert json.loads(seen[0].content) == {"question": "q"}
    assert output.answer == "30 days"
    assert output.retrieved[0].document_id == "retention"


async def test_timeouts_and_server_errors_are_typed() -> None:
    def slow(_: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("slow")

    with pytest.raises(CallTimeoutError):
        await application(httpx.MockTransport(slow)).invoke(case(), "eo-1")
    with pytest.raises(ApplicationCallError):
        await application(httpx.MockTransport(lambda _: httpx.Response(500))).invoke(case(), "eo-1")


def test_python_targets_need_the_allowlist() -> None:
    assert is_allowed("examples.rag_regression.app:answer_v1", ["examples.rag_regression.app:*"])
    assert not is_allowed("os:system", ["examples.rag_regression.app:*"])
    assert not is_allowed("examples.rag_regression.app", ["examples.rag_regression.app:*"])
    with pytest.raises(InvalidInputError):
        load_target("os:system", [])
