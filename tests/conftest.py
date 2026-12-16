"""Aislamiento de los tests: nunca usan credenciales reales ni abren conexiones a Internet.

Motivo (2026-12-05): un test llamo a load_dotenv(), las claves reales de REVE quedaron en el entorno y un test posterior
hizo peticiones REALES a la API (cuota limitada). Ahora (1) se limpian las credenciales antes y despues de cada test y
(2) cualquier conexion a un host que no sea local falla de inmediato.
"""
import os
import socket

import pytest

SECRETS = ("KR_API_KEY", "NOBIL_API_KEY", "UK_ECOMOVEMENT_TOKEN", "UK_GRIDSERVE_TOKEN", "UK_SHELL_TOKEN", "UK_UBITRICITY_TOKEN", "REVE_API_KEY", "REVE_API_KEY_2", "REVE_API_KEY_3", "AT_ECONTROL_API_KEY", "PL_EIPA_TOKEN", "HF_TOKEN", "HF_TOKEN_READ", "HF_LEASE_TOKEN", "HF_READ_ONLY", "HF_REPO", "S3_KEY_ID", "S3_SECRET", "S3_BUCKET")


def _clean():
    for k in SECRETS:
        os.environ.pop(k, None)


@pytest.fixture(autouse=True)
def _aislar(monkeypatch):
    _clean()
    real_connect = socket.socket.connect

    def guard(self, address, *a, **k):
        host = address[0] if isinstance(address, tuple) else address
        if str(host) not in ("127.0.0.1", "localhost", "::1") and not str(host).startswith("/"):
            raise RuntimeError(f"test bloqueado: intento de conexion de red real a {host}")
        return real_connect(self, address, *a, **k)

    monkeypatch.setattr(socket.socket, "connect", guard)
    yield
    _clean()
