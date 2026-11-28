"""Проверки сообщений об ошибках backend без сервера и Telegram."""

from types import SimpleNamespace

import httpx
import pytest
from pydantic import SecretStr

from app.bot import api_client
from app.core.request_context import get_correlation_id

DEFAULT_MESSAGE = "Не удалось выполнить запрос. Попробуйте позже."


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("response_body", "expected"),
    [
        ({"detail": "Сервис временно недоступен."}, "Сервис временно недоступен."),
        ({"detail": "  Попробуйте позже.  "}, "Попробуйте позже."),
        ({"detail": ""}, DEFAULT_MESSAGE),
        ({"detail": " \t\n "}, DEFAULT_MESSAGE),
        ({"detail": "x" * 1000}, "x" * 1000),
        ({"detail": "x" * 1001}, DEFAULT_MESSAGE),
        ({"detail": [{"msg": "PRIVATE_VALIDATION_DETAILS"}]}, DEFAULT_MESSAGE),
        ({"other": "PRIVATE_RESPONSE_BODY"}, DEFAULT_MESSAGE),
        (["PRIVATE_RESPONSE_BODY"], DEFAULT_MESSAGE),
        ("<html>PRIVATE_RESPONSE_BODY</html>", DEFAULT_MESSAGE),
    ],
)
async def test_backend_error_message_is_bounded_and_nonempty(
    monkeypatch: pytest.MonkeyPatch,
    response_body: object,
    expected: str,
) -> None:
    """Показывает короткую строку или резервный текст и восстанавливает контекст."""
    monkeypatch.setattr(
        api_client,
        "get_settings",
        lambda: SimpleNamespace(
            backend_url="https://backend.example",
            api_prefix="/api/v1",
            internal_api_key=SecretStr("PRIVATE_INTERNAL_KEY"),
        ),
    )
    requests = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        if isinstance(response_body, str):
            return httpx.Response(503, text=response_body)
        return httpx.Response(503, json=response_body)

    original_client = httpx.AsyncClient
    monkeypatch.setattr(
        api_client.httpx,
        "AsyncClient",
        lambda **kwargs: original_client(
            transport=httpx.MockTransport(handle), **kwargs
        ),
    )
    previous_context = get_correlation_id()
    with pytest.raises(api_client.BackendError) as error:
        await api_client._request_backend(
            method="POST",
            path="/trip-plan",
            payload={},
            request_timeout=1.0,
            timeout_message="Истекло время ожидания.",
            default_error_message=DEFAULT_MESSAGE,
        )
    assert str(error.value) == expected
    assert 0 < len(str(error.value)) <= 1000
    assert "PRIVATE_" not in str(error.value)
    assert len(requests) == 1
    assert get_correlation_id() == previous_context
