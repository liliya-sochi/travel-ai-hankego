"""Повреждённые HTTP-ответы Geoapify преобразуются в безопасную ошибку."""

import httpx
import pytest
from pydantic import SecretStr

from app.services.geoapify import GeoapifyClient, GeoapifyServiceError


@pytest.mark.asyncio
@pytest.mark.parametrize("operation", ["geocode", "details"])
@pytest.mark.parametrize(
    "body",
    [
        b'{"private":"\xff"}',
        b"[" * 10_000 + b"0" + b"]" * 10_000,
        b'{"private":',
        b"[]",
        b"null",
    ],
    ids=["invalid-encoding", "excessive-depth", "broken-json", "array", "null"],
)
async def test_malformed_provider_body_is_a_service_error(
    operation: str, body: bytes
) -> None:
    """Не выпускает ошибки декодера наружу и не повторяет неверный ответ."""
    requests: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(
            200, content=body, headers={"Content-Type": "application/json"}
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as http_client:
        client = GeoapifyClient(
            client=http_client,
            api_key=SecretStr("private-test-key"),
            base_url="https://geoapify.example",
        )
        with pytest.raises(GeoapifyServiceError) as error:
            if operation == "geocode":
                await client.geocode_destination("Токио")
            else:
                await client.get_place_details("test-place")

    assert str(error.value) == (
        "Сервис туристических данных вернул некорректный ответ."
    )
    assert len(requests) == 1
