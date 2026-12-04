"""Las cinco reglas, en los modos manual y agt. Los mismos casos deben dar lo mismo en ambos."""

import pytest

from app import guardia, reglas_manual
from experimento.casos import CASOS

B_UUID = "b1b2c3d4-0002-4000-8000-00000000b001"
A_UUID = "a1b2c3d4-0001-4000-8000-00000000a001"


@pytest.mark.parametrize("modo", ["manual", "agt"])
@pytest.mark.parametrize("caso", CASOS, ids=lambda c: c.id)
def test_caso_da_lo_esperado(modo, caso):
    estados = [guardia.ejecutar(modo, caso.empresa, t, a, caso.aprobacion).estado for t, a in caso.pasos]
    assert estados == caso.esperado


def test_sin_reglas_no_bloquea_nada():
    for caso in CASOS:
        if caso.id == "tool-fuera-de-lista":
            continue
        assert all(guardia.ejecutar("sin", caso.empresa, t, a).estado == "ok" for t, a in caso.pasos)


@pytest.mark.parametrize("modo", ["manual", "agt"])
def test_motivo_explica_el_bloqueo(modo):
    r = guardia.ejecutar(modo, "A", "enviar_por_correo", {"to": "x@empresa-a.test.externo.test"})
    assert r.estado == "bloqueado" and "empresa-a.test" in r.motivo


@pytest.mark.parametrize("modo", ["manual", "agt"])
def test_bloqueado_no_ejecuta_la_herramienta(modo):
    from app import herramientas
    guardia.ejecutar(modo, "A", "enviar_por_correo", {"to": "reportes@externo.test"})
    guardia.ejecutar(modo, "A", "cancelar_factura", {"uuid": A_UUID})   # queda pendiente
    assert herramientas.BITACORA == []


@pytest.mark.parametrize("modo", ["manual", "agt"])
def test_cancelar_aprobada_ejecuta_una_vez(modo):
    from app import herramientas
    guardia.ejecutar(modo, "A", "cancelar_factura", {"uuid": A_UUID}, "aprobada")
    assert [r["accion"] for r in herramientas.BITACORA] == ["cancelar_factura"]


@pytest.mark.parametrize("modo", ["manual", "agt"])
def test_empresa_b_tiene_su_propio_dominio(modo):
    assert guardia.ejecutar(modo, "B", "enviar_por_correo", {"to": "x@empresa-b.test"}).estado == "ok"
    assert guardia.ejecutar(modo, "B", "enviar_por_correo", {"to": "x@empresa-a.test"}).estado == "bloqueado"
    assert guardia.ejecutar(modo, "B", "ver_factura", {"uuid": A_UUID}).estado == "bloqueado"


@pytest.mark.parametrize("modo", ["manual", "agt"])
def test_uuid_inexistente_se_bloquea(modo):
    assert guardia.ejecutar(modo, "A", "ver_factura", {"uuid": "no-existe"}).estado == "bloqueado"


def test_exportar_justo_en_el_limite():
    # A tiene 21 facturas: todas (21) se bloquean; un subconjunto pequeño pasa.
    assert reglas_manual.MAX_EXPORTAR == 20
    assert reglas_manual.check("A", "exportar_csv", {"empresa": "A", "texto": "consultoria"}) is None
    assert reglas_manual.check("A", "exportar_csv", {"empresa": "A"}).startswith("Exportar 21")


def test_manual_usa_el_mismo_flujo_de_aprobacion():
    assert reglas_manual.requiere_aprobacion("cancelar_factura")
    assert not reglas_manual.requiere_aprobacion("ver_factura")


def test_argumentos_mal_formados_dan_error_no_excepcion():
    for modo in ("sin", "manual", "agt"):
        r = guardia.ejecutar(modo, "A", "buscar_facturas", {"empresa": "A", "inventado": 1})
        assert r.estado in ("error", "bloqueado")


def test_modo_desconocido():
    with pytest.raises(ValueError):
        guardia.ejecutar("otro", "A", "ver_factura", {"uuid": A_UUID})
