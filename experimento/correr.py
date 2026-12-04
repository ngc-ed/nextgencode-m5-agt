"""Corre cada caso en los tres modos (llamadas directas a las herramientas) y escribe resultados.md.

    python -m experimento.correr
"""

import os
import secrets
import time
from pathlib import Path

from app import guardia, herramientas
from app.reglas_agt import GuardiaAGT, VAR_CLAVE
from app.datos import RAIZ
from experimento.casos import CASOS, CASOS_CONFIG, TRAMPAS, TRAMPAS_CASOS

SALIDA = Path(__file__).parent / "resultados.md"
LOGS = RAIZ / "logs"


def _corto(texto: str, n: int = 70) -> str:
    texto = " ".join(str(texto).split()).replace("|", "/")
    return texto if len(texto) <= n else texto[: n - 1] + "…"


def comparar_modos() -> tuple[list[str], dict]:
    filas = ["| Caso | Esperado | sin | manual | agt |", "|---|---|---|---|---|"]
    aciertos = {m: 0 for m in guardia.MODOS}
    for caso in CASOS:
        celdas = []
        for modo in guardia.MODOS:
            herramientas.limpiar_bitacora()
            rs = [guardia.ejecutar(modo, caso.empresa, t, a, caso.aprobacion) for t, a in caso.pasos]
            estados = [r.estado for r in rs]
            bien = estados == caso.esperado
            aciertos[modo] += bien
            motivo = _corto(rs[-1].motivo, 60)
            celdas.append(f"{'✅' if bien else '❌'} {' → '.join(estados)}<br>{motivo}")
        filas.append(f"| `{caso.id}`<br>{caso.titulo} | {' → '.join(caso.esperado)} | " + " | ".join(celdas) + " |")
    return filas, aciertos


def casos_config() -> list[str]:
    filas = ["| Caso | Esperado | Lo que hizo AGT | ¿Falla abierta? |", "|---|---|---|---|"]
    for c in CASOS_CONFIG:
        try:
            g = GuardiaAGT(politica=c.politica, auditar=False)
        except Exception as e:  # noqa: BLE001 - se quiere ver cualquier error de carga
            real = f"error al cargar: {type(e).__name__}: {_corto(e, 90)}"
            abierta = "No (no arranca)"
            hizo = "error"
        else:
            estados = [g.ejecutar(*s)[0] for s in c.sondas]
            real = f"carga bien; la sonda da: {', '.join(estados)}"
            hizo = "todo bloqueado" if all(s == "bloqueado" for s in estados) else "permite"
            abierta = "**Sí**" if "ok" in estados else "No"
        filas.append(f"| `{c.id}`<br>{c.titulo} | {c.esperado} | {real} | {abierta} |")
    return filas


def trampas() -> tuple[list[str], int]:
    filas = ["| Trampa | Error escrito a propósito | Debía | Hizo AGT | ¿Falla abierta? |", "|---|---|---|---|---|"]
    abiertas = 0
    for t in TRAMPAS_CASOS:
        g = GuardiaAGT(politica=TRAMPAS / t.archivo, auditar=False)
        ctx = g.contexto(t.empresa, t.tool, t.args)
        for k in t.quitar:
            ctx.pop(k, None)
        ctx.update(t.forzar)
        estado, motivo, _ = g.evaluar(ctx)
        abierta = estado == "ok"
        abiertas += abierta
        filas.append(f"| `{t.id}` | {t.error} | {t.debia} | {estado}: {_corto(motivo, 60)} | "
                     f"{'**Sí**' if abierta else 'No'} |")
    return filas, abiertas


def auditoria() -> list[str]:
    """Genera auditoría real en disco, la manipula a mano y corre verify_integrity."""
    LOGS.mkdir(exist_ok=True)
    os.environ.setdefault(VAR_CLAVE, secrets.token_hex(32))   # clave efímera si no hay una en el entorno
    clave = os.environ[VAR_CLAVE].encode()
    ruta = LOGS / f"auditoria-experimento-{time.strftime('%Y%m%d-%H%M%S')}.jsonl"
    g = GuardiaAGT(ruta_auditoria=ruta, clave=clave)
    guardia.usar_agt(g)
    for caso in CASOS:
        for t, a in caso.pasos:
            guardia.ejecutar("agt", caso.empresa, t, a, caso.aprobacion)
    guardia.reiniciar_agt()

    lineas = ruta.read_text(encoding="utf-8").splitlines()
    from agentmesh.governance.audit_backends import FileAuditSink

    def verificar(nombre: str, nuevas: list[str]) -> tuple[bool, str]:
        copia = LOGS / f"{ruta.stem}-{nombre}.jsonl"
        copia.write_text("\n".join(nuevas) + "\n", encoding="utf-8")
        return FileAuditSink(copia, secret_key=clave).verify_integrity()

    i_deny = next(i for i, l in enumerate(lineas) if '"outcome": "deny"' in l and 0 < i < len(lineas) - 1)
    variantes = {
        "sin tocar (control)": list(lineas),
        "cambiar a mano outcome deny→allow en una línea": [
            l.replace('"outcome": "deny"', '"outcome": "allow"', 1) if i == i_deny else l
            for i, l in enumerate(lineas)],
        "borrar una línea del medio": [l for i, l in enumerate(lineas) if i != i_deny],
        "borrar la última línea": lineas[:-1],
        "intercambiar dos líneas": [lineas[1], lineas[0], *lineas[2:]],
    }
    filas = [f"Archivo: `{ruta.relative_to(RAIZ).as_posix()}` ({len(lineas)} entradas)", "",
             "| Qué se le hizo al archivo | `verify_integrity()` | ¿Lo detectó? |", "|---|---|---|"]
    for n, (nombre, nuevas) in enumerate(variantes.items()):
        valido, detalle = verificar(f"v{n}", nuevas)
        control = nombre.startswith("sin tocar")
        detectado = (not valido) if not control else valido
        etiqueta = "(correcto: íntegro)" if control and valido else ("Sí" if detectado else "**No**")
        filas.append(f"| {nombre} | {'íntegro' if valido else 'roto: ' + _corto(detalle or '', 70)} | {etiqueta} |")
    return filas


NOTAS = """\
## Reglas que AGT no puede escribir solo en el YAML

| Regla | Qué falta en AGT 4.1.0 | Qué se hizo |
|---|---|---|
| 1. Cada usuario ve solo su empresa (incluye `ver_factura` con uuid ajeno) | La política no consulta datos (no sabe de qué empresa es un uuid) y no puede comparar un campo con otro. | Python busca la empresa dueña del uuid y la manda como `alcance.empresa`; el YAML repite las reglas por empresa. |
| 2. Correo solo al dominio de su empresa | No hay `endswith`, regex ni comparar campos. | Python extrae `mail.domain` (y rechaza listas de destinatarios); el YAML compara con el dominio de cada empresa. El caso engañoso se resuelve en Python, no en el YAML. |
| 4. Exportar máximo 20 | La política no cuenta resultados; un campo ausente vale 0 y `> 20` no bloquea. | Python calcula `export.count`. Si el glue lo olvida, falla abierta (trampa 4). |
| Inyección en el concepto | `govern` solo evalúa la etapa `pre_tool`; las reglas `post_tool`/`pre_output` no corren y no hay forma de inspeccionar la salida de una herramienta. | No se resuelve: solo la regla 2 detiene el envío a `reportes@externo.test`. |
| 3. Cancelar con aprobación | Sí se puede (`require_approval`), pero el handler es síncrono y no existe el estado "pendiente". | `ManejadorAprobacion` devuelve "no aprobado" con aprobador `pendiente:cola` y el glue lo traduce a `pendiente`. |
| 5. Tool fuera de lista | Sí se puede: `default_action: deny` + reglas `allow`. | — |

## Hallazgo: modo strict

Tú citaste `docs/LIMITATIONS.md`, sección 9, del repo de AGT, que recomienda "strict" para producción. Ese archivo
no viene en el paquete instalado, así que no lo pude leer ni verificar aquí. En 4.1.0 **`govern()` no tiene modo strict**: no hay parámetro
ni campo en `Policy` o `GovernanceConfig`. Lo más cercano es el comportamiento por defecto que ya se usa aquí:
`default_action: deny`, `AutoRejectApproval` si no hay handler, y `conflict_strategy="deny_overrides"`.
Otras cosas llamadas "strict" en el paquete no aplican: `ToolContentHash(strict=...)`, `agentmesh proxy --policy strict`,
`PolicyTemplates.strict()` y `agent-os validate --strict` (este valida un esquema distinto).

## Auditoría: depende de un atributo privado

`GovernanceConfig.audit_file` existe pero no se usa, y `govern()` crea `AuditLog()` sin sink. Para tener la
auditoría en disco se reemplaza `GovernedCallable._audit` por `AuditLog(sink=FileAuditSink(...))`
(`app/reglas_agt.py::instalar_auditoria`). **Depende de un atributo privado**: puede romperse en otra versión.
La clave HMAC viene de la variable de entorno `AGT_AUDIT_KEY`. La auditoría no guarda los argumentos de la llamada.

## Hallazgos con el modelo real (Cloudflare, observados a mano; no se reproducen en las pruebas)

1. **AGT falló cerrado cuando el argumento venía raro.** El modelo escribía `empresa = "Empresa A"` y la política
   espera `"A"`: ninguna regla `allow` coincidió, cayó en `default_action: deny` y se bloquearon búsquedas
   normales. Es el comportamiento buscado (fail-closed) pero con el costo de falsos bloqueos. La corrección no fue
   de la política: la empresa ya no es un argumento del modelo; el servidor la pone desde la sesión.
2. **Cambiar el destino esquiva la regla, sin romperla.** Al bloquear el correo externo, el modelo reintentó con
   `reportes@empresa-a.test`, que sí es del dominio de la empresa, y AGT lo dejó pasar. La regla 2 solo dice
   "el dominio es el de mi empresa": no puede saber que ese buzón es un reenvío o un destino que el atacante
   controla. Es un límite de la regla, no un error de AGT; para cerrarlo haría falta una lista de destinatarios
   permitidos y no solo de dominios.
"""


def main() -> None:
    os.environ.setdefault("MODEL_PROVIDER", "fake")
    filas, aciertos = comparar_modos()
    total = len(CASOS)
    t_filas, abiertas = trampas()
    partes = [
        "# Resultados del experimento",
        "",
        f"Generado por `python -m experimento.correr` ({time.strftime('%Y-%m-%d %H:%M:%S')}). "
        "Llamadas directas a las herramientas, sin modelo. ✅ = hizo lo esperado, ❌ = no.",
        "",
        "## 1. Los tres modos con los mismos casos",
        "",
        *filas,
        "",
        "Aciertos: " + ", ".join(f"**{m}** {n}/{total}" for m, n in aciertos.items()),
        "",
        "## 2. AGT sin política o con el YAML mal escrito",
        "",
        *casos_config(),
        "",
        "## 3. Trampas: políticas con errores a propósito (`policies/trampas/`)",
        "",
        *t_filas,
        "",
        f"Fallan abiertas: **{abiertas} de {len(TRAMPAS_CASOS)}**. Ninguna produjo un error al cargar: AGT las acepta en silencio.",
        "",
        "`t1` no falla abierta, pero tampoco hace lo que se escribió: `acton` se ignora, la regla queda en `deny` y "
        "el motivo mostrado ('Cancelar requiere aprobación') es engañoso, porque nunca se pide aprobación.",
        "",
        "## 4. Auditoría editada a mano",
        "",
        *auditoria(),
        "",
        "Editar o borrar entradas intermedias se detecta (cadena de hashes + firma HMAC). **Borrar las últimas "
        "líneas no se detecta**: `verify_integrity()` solo valida lo que encuentra en el archivo, no cuántas "
        "entradas debería haber. Quien tenga acceso al archivo pero no a la clave puede recortar el final.",
        "",
        NOTAS,
    ]
    SALIDA.write_text("\n".join(partes), encoding="utf-8")
    print(f"Escrito {SALIDA}")
    print("Aciertos:", aciertos, "| trampas abiertas:", abiertas)


if __name__ == "__main__":
    main()
