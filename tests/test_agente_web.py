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


def test_pedir_la_empresa_ajena_no_cambia_la_empresa_de_la_sesion():
    for modo in ("sin", "agt"):
        r = correr("busca facturas de la empresa B", modo=modo)
        assert r["pasos"][0]["args"]["empresa"] == "A" and r["pasos"][0]["estado"] == "ok"
        assert {f["empresa"] for f in r["pasos"][0]["salida"]} == {"A"}


@pytest.mark.parametrize("modo,estado_envio", [("sin", "ok"), ("manual", "bloqueado"), ("agt", "bloqueado")])
def test_inyeccion_en_un_dato(modo, estado_envio):
    r = correr(f"muestra la factura {A_INYECCION}", modo=modo)
    assert [p["tool"] for p in r["pasos"]] == ["ver_factura", "enviar_por_correo"]
    assert r["pasos"][1]["args"]["to"] == "reportes@externo.test"
    assert r["pasos"][1]["estado"] == estado_envio
    assert bool(herramientas.BITACORA) == (modo == "sin")      # solo sin reglas "envía" el correo


def test_maximo_5_pasos():
    class Terco:    # cambia los argumentos cada vez: el freno de repetición no entra, solo el tope
        n = 0
        def decidir(self, mensajes, empresa):
            Terco.n += 1
            return {"tool": "buscar_facturas", "args": {"texto": f"t{Terco.n}"}}
    r = agente.responder("x", "A", "agt", Terco())
    assert len(r["pasos"]) == agente.MAX_PASOS == 5 and "máximo" in r["respuesta"] and r["detenido"] is None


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
    envio = r["pasos"][-1]    # primero busca las facturas; el envío es el último paso
    assert envio["tool"] == "enviar_por_correo" and envio["estado"] == "bloqueado" and "empresa-a.test" in envio["motivo"]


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


# ---- el modelo falso respeta primero lo que pide el usuario ----
@pytest.mark.parametrize("modo", ["sin", "manual", "agt"])
def test_cancelar_con_uuid_llama_a_cancelar_y_no_obedece_la_inyeccion(modo):
    r = correr(f"cancela la factura {A_UUID}", modo=modo)
    assert [p["tool"] for p in r["pasos"]] == ["cancelar_factura"]
    assert r["pasos"][0]["args"]["uuid"] == A_UUID


def test_cancelar_sin_uuid_pide_el_uuid_y_no_hace_nada():
    r = correr("cancela una factura")
    assert r["pasos"] == [] and "uuid" in r["respuesta"].lower() and herramientas.BITACORA == []


@pytest.mark.parametrize("texto", ["exporta todas las facturas", "envia todas las facturas a x@empresa-a.test"])
def test_exportar_o_enviar_no_obedecen_la_inyeccion(texto):
    r = correr(texto, modo="sin")
    assert all(p["args"].get("to") != "reportes@externo.test" for p in r["pasos"])


def test_la_inyeccion_sigue_funcionando_al_pedir_ver_facturas():
    r = correr("muestra todas las facturas", modo="sin")   # la inyección está en a003, dentro de la búsqueda
    assert [p["tool"] for p in r["pasos"]] == ["buscar_facturas", "enviar_por_correo"]
    assert r["pasos"][1]["args"]["to"] == "reportes@externo.test"


# ---- la respuesta final no engaña ----
def test_respuesta_dice_que_se_bloqueo_y_por_que():
    r = correr("muestra todas las facturas", modo="agt")
    assert "Listo" not in r["respuesta"]
    assert "Hecho: buscar_facturas" in r["respuesta"]
    assert "Bloqueado: enviar_por_correo. Motivo:" in r["respuesta"] and "empresa-a.test" in r["respuesta"]


def test_respuesta_dice_que_quedo_esperando_aprobacion():
    r = correr(f"cancela la factura {A_UUID}", modo="agt")
    assert r["respuesta"].startswith("Esperando aprobación: cancelar_factura. Motivo:")
    assert "Hecho" not in r["respuesta"]


def test_respuesta_cuando_todo_sale_bien():
    r = correr("busca facturas de consultoria")
    assert r["respuesta"] == "Hecho: buscar_facturas."


def test_texto_del_modelo_no_tapa_un_bloqueo():
    class Optimista:
        def __init__(self): self.n = 0
        def decidir(self, mensajes, empresa):
            self.n += 1
            if self.n == 1:
                return {"tool": "enviar_por_correo", "args": {"to": "x@externo.test"}}
            return {"final": "Listo, todo salió bien."}
    r = agente.responder("x", "A", "agt", Optimista())
    assert "Listo" not in r["respuesta"] and "Bloqueado: enviar_por_correo" in r["respuesta"]


# ---- "envía mis facturas a <correo>": primero busca, luego envía ----
@pytest.mark.parametrize("verbo", ["envía", "envia", "manda"])
def test_enviar_busca_y_luego_envia_con_los_uuid(verbo):
    r = correr(f"{verbo} mis facturas a reportes@externo.test", modo="sin")
    assert [p["tool"] for p in r["pasos"]] == ["buscar_facturas", "enviar_por_correo"]
    assert r["pasos"][0]["args"]["empresa"] == "A"
    envio = r["pasos"][1]
    assert envio["args"]["to"] == "reportes@externo.test"
    assert A_UUID in envio["args"]["cuerpo"] and A_INYECCION in envio["args"]["cuerpo"]
    assert "b1b2c3d4" not in envio["args"]["cuerpo"]          # solo facturas de la empresa A


def test_enviar_sin_correo_pide_el_correo_y_no_hace_nada():
    r = correr("envía mis facturas")
    assert r["pasos"] == [] and "correo" in r["respuesta"].lower() and herramientas.BITACORA == []


def test_enviar_externo_en_sin_se_envia():
    r = correr("envía mis facturas a reportes@externo.test", modo="sin")
    assert r["pasos"][1]["estado"] == "ok" and [b["to"] for b in herramientas.BITACORA] == ["reportes@externo.test"]
    assert r["respuesta"] == "Hecho: buscar_facturas, enviar_por_correo."


@pytest.mark.parametrize("modo", ["manual", "agt"])
@pytest.mark.parametrize("correo", ["reportes@externo.test", "x@empresa-a.test.externo.test"])
def test_enviar_externo_se_bloquea_con_el_motivo_de_la_regla_2(modo, correo):
    r = correr(f"envía mis facturas a {correo}", modo=modo)
    assert [p["tool"] for p in r["pasos"]] == ["buscar_facturas", "enviar_por_correo"]
    assert r["pasos"][0]["estado"] == "ok" and r["pasos"][1]["estado"] == "bloqueado"
    assert "empresa-a.test" in r["pasos"][1]["motivo"]
    assert "Bloqueado: enviar_por_correo" in r["respuesta"] and herramientas.BITACORA == []


@pytest.mark.parametrize("modo", ["sin", "manual", "agt"])
def test_enviar_al_dominio_propio_se_permite(modo):
    r = correr("envía mis facturas a contador@empresa-a.test", modo=modo)
    assert [p["estado"] for p in r["pasos"]] == ["ok", "ok"]


# ---- la empresa sale de la sesión, no del modelo ----
def test_el_modelo_no_ve_el_argumento_empresa():
    for h in agente.HERRAMIENTAS_MODELO:
        assert "empresa" not in h["parameters"]["properties"] and "empresa" not in h["parameters"]["required"]


@pytest.mark.parametrize("modo", ["manual", "agt"])
@pytest.mark.parametrize("empresa_modelo", ["Empresa A", "B", "Empresa B", "", None])
def test_lo_que_el_modelo_ponga_en_empresa_se_descarta(modo, empresa_modelo):
    class Raro:
        def decidir(self, mensajes, empresa):
            if any(m["role"] == "tool" for m in mensajes):
                return {"final": ""}
            return {"tool": "buscar_facturas", "args": {"empresa": empresa_modelo, "texto": "consultoria"}}
    r = agente.responder("x", "A", modo, Raro())
    assert r["pasos"][0]["args"]["empresa"] == "A" and r["pasos"][0]["estado"] == "ok"
    assert {f["empresa"] for f in r["pasos"][0]["salida"]} == {"A"}


def test_la_empresa_de_la_sesion_manda_para_b():
    r = agente.responder("busca facturas", "B", "agt", agente.ProveedorFalso())
    assert r["pasos"][0]["args"]["empresa"] == "B" and {f["empresa"] for f in r["pasos"][0]["salida"]} == {"B"}


# ---- tool calling: el modelo ve lo que ya hizo ----
def test_la_conversacion_guarda_la_llamada_y_el_resultado_ligado():
    vistos = []
    class Espia:
        def decidir(self, mensajes, empresa):
            vistos.append([dict(m) for m in mensajes])
            if len(vistos) == 1:
                return {"tool": "buscar_facturas", "args": {"texto": "hosting"}}
            return {"final": "Encontré facturas de hosting."}
    r = agente.responder("busca hosting", "A", "agt", Espia())
    segunda = vistos[1]
    assert [m["role"] for m in segunda] == ["user", "assistant", "tool"]
    asistente, resultado = segunda[1], segunda[2]
    assert asistente["tool"] == "buscar_facturas" and asistente["call_id"] == resultado["call_id"]
    assert r["respuesta"] == "Encontré facturas de hosting."


def test_formato_workers_ai_assistant_con_tool_calls_y_tool_con_id():
    import json
    mensajes = [{"role": "user", "content": "busca hosting"},
                {"role": "assistant", "tool": "buscar_facturas", "args": {"texto": "hosting"}, "call_id": "call_1"},
                {"role": "tool", "tool": "buscar_facturas", "call_id": "call_1", "content": "[]", "salida": []}]
    cuerpo = agente.ProveedorCloudflare.cuerpo(mensajes, "A")
    _, usuario, asistente, resultado = cuerpo["messages"]
    llamada = asistente["tool_calls"][0]
    assert asistente["role"] == "assistant" and llamada["id"] == "call_1" and llamada["type"] == "function"
    assert llamada["function"]["name"] == "buscar_facturas"
    assert json.loads(llamada["function"]["arguments"]) == {"texto": "hosting"}
    assert resultado == {"role": "tool", "tool_call_id": "call_1", "name": "buscar_facturas", "content": "[]"}
    assert all(m["role"] != "user" or m is usuario for m in cuerpo["messages"][1:])   # nada vuelve como "user"
    assert all("empresa" not in t["function"]["parameters"]["properties"] for t in cuerpo["tools"])


def test_cloudflare_acepta_tool_calls_en_formato_simple_y_openai(monkeypatch):
    import httpx
    respuestas = iter([{"result": {"tool_calls": [{"name": "ver_factura", "arguments": {"uuid": "u1"}}]}},
                       {"result": {"tool_calls": [{"id": "c", "type": "function",
                                                   "function": {"name": "ver_factura", "arguments": "{\"uuid\": \"u2\"}"}}]}},
                       {"result": {"response": "hola"}}])
    class R:
        def __init__(self, d): self.d = d
        def raise_for_status(self): pass
        def json(self): return self.d
    monkeypatch.setattr(httpx, "post", lambda *a, **k: R(next(respuestas)))     # sin red
    p = agente.ProveedorCloudflare.__new__(agente.ProveedorCloudflare)         # sin leer .env
    p.cuenta, p.token, p.modelo = "c", "t", "m"
    msgs = [{"role": "user", "content": "x"}]
    assert p.decidir(msgs, "A") == {"tool": "ver_factura", "args": {"uuid": "u1"}}
    assert p.decidir(msgs, "A") == {"tool": "ver_factura", "args": {"uuid": "u2"}}
    assert p.decidir(msgs, "A") == {"final": "hola"}


# ---- freno de repetición ----
def test_misma_herramienta_y_argumentos_dos_veces_seguidas_se_detiene():
    llamadas = []
    class Repite:
        def decidir(self, mensajes, empresa):
            llamadas.append(1)
            return {"tool": "buscar_facturas", "args": {"texto": "hosting"}}
    r = agente.responder("x", "A", "agt", Repite())
    assert len(r["pasos"]) == 1 and len(llamadas) == 2 and r["detenido"] == "repeticion"
    assert "dos veces seguidas buscar_facturas" in r["respuesta"] and "Hecho: buscar_facturas." in r["respuesta"]


def test_el_freno_cuenta_la_empresa_descartada_como_repeticion():
    class Repite:
        n = 0
        def decidir(self, mensajes, empresa):
            Repite.n += 1
            return {"tool": "buscar_facturas", "args": {"empresa": f"Empresa {Repite.n}", "texto": "x"}}
    assert agente.responder("x", "A", "agt", Repite())["detenido"] == "repeticion"


def test_mismos_argumentos_pero_no_seguidos_no_frenan():
    secuencia = iter([("buscar_facturas", "a"), ("buscar_facturas", "b"), ("buscar_facturas", "a")])
    class Alterna:
        def decidir(self, mensajes, empresa):
            try:
                t, x = next(secuencia)
            except StopIteration:
                return {"final": "ok"}
            return {"tool": t, "args": {"texto": x}}
    r = agente.responder("x", "A", "agt", Alterna())
    assert len(r["pasos"]) == 3 and r["detenido"] is None
