"""Fixtures for the harness tests."""

import shutil
import subprocess
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.harness import mock_server


@pytest.fixture(scope="session", autouse=True)
def _harness_certs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Provide a throw-away TLS key pair if the local private key is missing.

    ``certs/key.pem`` is git-ignored on purpose, so a fresh checkout (e.g. CI)
    has only the public ``cert.pem``. In that case generate a self-signed pair
    for the test session and point the mock server to it.
    """
    if mock_server.KEY_PATH.exists():
        yield
        return

    openssl = shutil.which("openssl")
    if openssl is None:
        pytest.skip("certs/key.pem is missing and openssl is not available")

    certs_dir: Path = tmp_path_factory.mktemp("harness_certs")
    cert_path = certs_dir / "cert.pem"
    key_path = certs_dir / "key.pem"
    subprocess.run(  # noqa: S603
        [
            openssl,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=127.0.0.1",
            "-addext",
            "subjectAltName=IP:127.0.0.1",
            "-keyout",
            str(key_path),
            "-out",
            str(cert_path),
        ],
        check=True,
        capture_output=True,
    )

    original = (mock_server.CERT_PATH, mock_server.KEY_PATH)
    mock_server.CERT_PATH, mock_server.KEY_PATH = cert_path, key_path
    try:
        yield
    finally:
        mock_server.CERT_PATH, mock_server.KEY_PATH = original
