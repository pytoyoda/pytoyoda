"""Need for pytest or else it will cause an import error in pytest."""

from pathlib import Path

import httpx
import pytest
import respx

from pytoyoda.controller import Controller

_TOKEN_CACHE = Controller._TOKEN_CACHE  # pylint: disable=W0212

TEST_USER = "user@email.info"
TEST_PASSWORD = "password"
TEST_TOKEN = "eyJ0eXAiOiJKV1QiLCJraWQiOiJZeVZ2SEU5d0xKNDBWVEpyc3pBNDJ6eTNyWjg9IiwiYWxnIjoiUlMyNTYifQ"  # noqa: E501
TEST_UUID = "12345678-1234-1234-1234-123456789012"


@pytest.fixture(scope="module")
def data_folder(request) -> str:
    """Return the folder containing test files."""
    return str(Path(request.module.__file__).parent / "data")


@pytest.fixture(scope="function")
def remove_cache() -> None:
    """Remove the credentials cache if it exists."""
    _TOKEN_CACHE.clear()


class HTTPXMock:
    """Register queued responses per method and URL on top of respx.

    Responses for the same method and URL are returned in registration order;
    the last one is repeated if the endpoint is called more often.
    """

    def __init__(self, router: respx.MockRouter) -> None:
        """Wrap the given respx router."""
        self._router = router
        self._queues: dict[tuple[str, str], list[httpx.Response]] = {}

    def add_response(  # noqa: PLR0913
        self,
        method: str,
        url: str,
        status_code: int = 200,
        content: str | bytes | None = None,
        text: str | None = None,
        headers: dict | None = None,
    ) -> None:
        """Queue a response for a method and URL."""
        response = httpx.Response(
            status_code,
            content=content if content is not None else (text or "").encode(),
            headers=headers,
        )
        key = (method.upper(), url)
        if key not in self._queues:
            queue: list[httpx.Response] = []
            self._queues[key] = queue
            self._router.route(method=key[0], url=url).mock(
                side_effect=lambda _request, queue=queue: (
                    queue.pop(0) if len(queue) > 1 else queue[0]
                )
            )
        self._queues[key].append(response)


@pytest.fixture
def httpx_mock():
    """Mock all httpx requests and fail on requests without a registered route."""
    with respx.mock(assert_all_called=True, assert_all_mocked=True) as router:
        yield HTTPXMock(router)
