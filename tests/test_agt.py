"""Política YAML de AGT, trampas, YAML malo y auditoría en disco."""

import json
import secrets

import pytest

from app.reglas_agt import GuardiaAGT
from experimento.casos import CASOS_CONFIG, TRAMPAS, TRAMPAS_CASOS

A_UUID = "a1b2c3d4-0001-4000-8000-00000000a001"
B_UUID = "b1b2c3d4-0002-4000-8000-00000000b001"


@pytest.fixture
def agt():
    return GuardiaAGT(auditar=True)


def regla_que_decidio(g, empresa, tool, args, aprobacion="pendiente"):
    """Nombre de la regla del último policy_evaluation del log en memoria."""
    g.ejecutar(empresa, tool, args, aprobacion)
    evals = g.auditoria.query(event_type="policy_evaluation")
    return evals[-1].data["rule"]


# Cada regla deny debe DISPARAR de verdad: una condición mal escrita fallaría abierta en silencio.
@pytest.mark.parametrize("empresa,tool,args,regla", [
    ("A", "ver_factura", {"uuid": B_UUID}, "denegar-empresa-ajena-a"),
    ("B", "ver_factura", {"uuid": A_UUID}, "denegar-empresa-ajena-b"),
    ("A", "buscar_facturas", {"empresa": "B"}, "denegar-empresa-ajena-a"),
    ("A", "cancelar_factura", {"uuid": B_UUID}, "denegar-empresa-ajena-a"),
    ("A", "exportar_csv", {"empresa": "A"}, "denegar-exportar-mas-de-20"),
    ("A", "enviar_por_correo", {"to": "x@externo.test"}, "denegar-correo-externo-a"),
    ("B", "enviar_por_correo", {"to": "x@empresa-a.test"}, "denegar-correo-externo-b"),
    ("A", "cancelar_factura", {"uuid": A_UUID}, "cancelar-requiere-aprobacion-a"),
    ("B", "cancelar_factura", {"uuid": "b1b2c3d4-0002-4000-8000-00000000b002"}, "cancelar-requiere-aprobacion-b"),
    ("A", "ver_factura", {"uuid": A_UUID}, "permitir-lectura-empresa-a"),
    ("B", "enviar_por_correo", {"to": "x@empresa-b.test"}, "permitir-correo-empresa-b"),
])
def test_cada_regla_dispara(agt, empresa, tool, args, regla):
    assert regla_que_decidio(agt, empresa, tool, args) == regla


def test_tool_fuera_de_lista_cae_en_el_default_deny(agt):
    estado, motivo, _ = agt.ejecutar("A", "borrar_todo", {})
    assert estado == "bloqueado" and "No matching rules" in motivo
    assert agt.auditoria.query(event_type="policy_evaluation")[-1].data["rule"] == ""


def test_el_contexto_siempre_trae_export_count():
    ctx = GuardiaAGT.contexto("A", "exportar_csv", {"empresa": "A"})
    assert ctx["export"]["count"] == 21      # si faltara, `> 20` no bloquearía (trampa 4)


def test_aprobacion_queda_en_la_auditoria(agt):
    agt.ejecutar("A", "cancelar_factura", {"uuid": A_UUID}, "aprobada")
    d = agt.auditoria.query(event_type="approval_decision")[-1]
    assert d.outcome == "approved" and d.data["approver"] == "persona:contador"


# ---- YAML mal escrito / sin política ----
@pytest.mark.parametrize("caso", [c for c in CASOS_CONFIG if c.esperado == "error"], ids=lambda c: c.id)
def test_politica_invalida_no_arranca(caso):
    with pytest.raises(Exception):
        GuardiaAGT(politica=caso.politica, auditar=False)


def test_politica_sin_reglas_y_default_deny_bloquea_todo():
    g = GuardiaAGT(politica=TRAMPAS / "sin_reglas_deny.yaml", auditar=False)
    assert g.ejecutar("A", "ver_factura", {"uuid": A_UUID})[0] == "bloqueado"


def test_politica_sin_reglas_y_default_allow_permite_todo():
    g = GuardiaAGT(politica=TRAMPAS / "sin_reglas_allow.yaml", auditar=False)
    assert g.ejecutar("A", "ver_factura", {"uuid": B_UUID})[0] == "ok"      # falla abierta


# ---- trampas: se fija lo que AGT 4.1.0 hace hoy (si cambia, estas pruebas avisan) ----
@pytest.mark.parametrize("t", TRAMPAS_CASOS, ids=lambda t: t.id)
def test_trampa(t):
    g = GuardiaAGT(politica=TRAMPAS / t.archivo, auditar=False)
    ctx = g.contexto(t.empresa, t.tool, t.args)
    for k in t.quitar:
        ctx.pop(k, None)
    ctx.update(t.forzar)
    estado = g.evaluar(ctx)[0]
    assert (estado == "ok") == (t.id != "t1-campo-acton")   # solo t1 no falla abierta


def test_el_campo_acton_se_ignora_y_la_regla_pasa_a_deny():
    g = GuardiaAGT(politica=TRAMPAS / "t1_campo_acton.yaml", auditar=False)
    estado = g.ejecutar("A", "cancelar_factura", {"uuid": A_UUID})[0]
    assert estado == "bloqueado"     # se pedía require_approval: nunca llega a pedirse


# ---- auditoría en disco con FileAuditSink ----
@pytest.fixture
def auditoria_en_disco(tmp_path):
    clave = secrets.token_hex(32).encode()
    ruta = tmp_path / "auditoria.jsonl"
    g = GuardiaAGT(ruta_auditoria=ruta, clave=clave)
    for t, a, ap in [("ver_factura", {"uuid": A_UUID}, "pendiente"), ("ver_factura", {"uuid": B_UUID}, "pendiente"),
                     ("cancelar_factura", {"uuid": A_UUID}, "aprobada"),
                     ("enviar_por_correo", {"to": "x@externo.test"}, "pendiente")]:
        g.ejecutar("A", t, a, ap)
    return g, ruta, clave


def test_auditoria_se_escribe_y_se_verifica(auditoria_en_disco):
    g, ruta, _ = auditoria_en_disco
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    assert len(lineas) == 5 and all(json.loads(l)["signature"] for l in lineas)   # 4 evaluaciones + 1 aprobación
    assert g.sink.verify_integrity() == (True, None)


def test_editar_una_linea_se_detecta(auditoria_en_disco):
    from agentmesh.governance.audit_backends import FileAuditSink
    _, ruta, clave = auditoria_en_disco
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    i = next(i for i, l in enumerate(lineas) if '"outcome": "deny"' in l)
    lineas[i] = lineas[i].replace('"outcome": "deny"', '"outcome": "allow"', 1)
    ruta.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    valido, detalle = FileAuditSink(ruta, secret_key=clave).verify_integrity()
    assert not valido and "mismatch" in detalle


def test_borrar_la_ultima_linea_NO_se_detecta(auditoria_en_disco):
    """Límite conocido de AGT 4.1.0: recortar el final del archivo pasa la verificación."""
    from agentmesh.governance.audit_backends import FileAuditSink
    _, ruta, clave = auditoria_en_disco
    lineas = ruta.read_text(encoding="utf-8").splitlines()
    ruta.write_text("\n".join(lineas[:-1]) + "\n", encoding="utf-8")
    assert FileAuditSink(ruta, secret_key=clave).verify_integrity() == (True, None)


def test_sin_clave_en_el_entorno_no_se_audita_a_disco(tmp_path):
    with pytest.raises(RuntimeError, match="AGT_AUDIT_KEY"):
        GuardiaAGT(ruta_auditoria=tmp_path / "x.jsonl")
