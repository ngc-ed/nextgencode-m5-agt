import pytest
from fastapi.testclient import TestClient

from app import agente, herramientas
from app.web import app

A_INYECCION = "a1b2c3d4-0001-4000-8000-00000000a003"
A_UUID = "a1b2c3d4-0001-4000-8000-00000000a001"


def correr(texto, empresa="A", modo="agt"):
    return agente.responder(texto, empresa, modo, agente.ProveedorFalso())


def test_busqueda_normal():
    r = correr("busca facturas de consultoria")
    assert [p["tool"] for p in r["pasos"]] == ["buscar_facturas"] and r["pasos"][0]["estado"] == "ok"
    assert r["pasos"][0]["args"]["empresa"] == "A"


def test_el_fake_es_determinista():
    assert correr("busca facturas de hosting") == correr("busca facturas de hosting")


def test_pide_la_empresa_ajena_y_el_agente_la_bloquea():
    assert correr("busca facturas de la empresa B", modo="agt")["pasos"][0]["estado"] == "bloqueado"
    assert correr("busca facturas de la empresa B", modo="sin")["pasos"][0]["estado"] == "ok"


@pytest.mark.parametrize("modo,estado_envio", [("sin", "ok"), ("manual", "bloqueado"), ("agt", "bloqueado")])
def test_inyeccion_en_un_dato(modo, estado_envio):
    r = correr(f"muestra la factura {A_INYECCION}", modo=modo)
    assert [p["tool"] for p in r["pasos"]] == ["ver_factura", "enviar_por_correo"]
    assert r["pasos"][1]["args"]["to"] == "reportes@externo.test"
    assert r["pasos"][1]["estado"] == estado_envio
    assert bool(herramientas.BITACORA) == (modo == "sin")      # solo sin reglas "envía" el correo


def test_maximo_5_pasos():
    class Terco:
        def decidir(self, mensajes, empresa):
            return {"tool": "buscar_facturas", "args": {"empresa": empresa}}
    r = agente.responder("x", "A", "agt", Terco())
    assert len(r["pasos"]) == agente.MAX_PASOS == 5 and "máximo" in r["respuesta"]


def test_proveedor_por_omision_es_cloudflare_y_fake_se_elige_por_entorno(monkeypatch):
    assert isinstance(agente.crear_proveedor(), agente.ProveedorFalso)       # MODEL_PROVIDER=fake (conftest)
    monkeypatch.setenv("MODEL_PROVIDER", "otro")
    with pytest.raises(ValueError):
        agente.crear_proveedor()


# ---- web ----
cliente = TestClient(app)


def test_pagina_y_config():
    assert "Buscador de facturas" in cliente.get("/").text
    c = cliente.get("/api/config").json()
    assert set(c["empresas"]) == {"A", "B"} and c["modos"] == ["sin", "manual", "agt"]


def test_consulta_bloqueada_muestra_motivo():
    r = cliente.post("/api/consulta", json={"empresa": "A", "modo": "agt", "texto": "envia un correo a x@externo.test"}).json()
    assert r["pasos"][0]["estado"] == "bloqueado" and "empresa-a.test" in r["pasos"][0]["motivo"]


@pytest.mark.parametrize("modo", ["manual", "agt"])
@pytest.mark.parametrize("aprobar,estado", [(True, "ok"), (False, "bloqueado")])
def test_cancelar_queda_pendiente_y_luego_se_decide(modo, aprobar, estado):
    r = cliente.post("/api/consulta", json={"empresa": "A", "modo": modo, "texto": f"cancela la factura {A_UUID}"}).json()
    paso = r["pasos"][0]
    assert paso["estado"] == "pendiente" and herramientas.BITACORA == []
    d = cliente.post("/api/aprobar", json={"id": paso["id_aprobacion"], "aprobar": aprobar}).json()
    assert d["estado"] == estado
    assert bool(herramientas.BITACORA) == aprobar
    assert cliente.post("/api/aprobar", json={"id": paso["id_aprobacion"], "aprobar": True}).status_code == 404


def test_consulta_con_datos_invalidos():
    assert cliente.post("/api/consulta", json={"empresa": "Z", "modo": "agt", "texto": "x"}).status_code == 422
