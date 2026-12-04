import pytest

from app import guardia, herramientas


@pytest.fixture(autouse=True)
def entorno_limpio(monkeypatch):
    monkeypatch.setenv("MODEL_PROVIDER", "fake")
    monkeypatch.delenv("AGT_AUDIT_KEY", raising=False)   # sin clave no se escribe auditoría a disco
    guardia.reiniciar_agt()
    herramientas.limpiar_bitacora()
    yield
    guardia.reiniciar_agt()
