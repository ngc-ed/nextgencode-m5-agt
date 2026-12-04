# Buscador de facturas (reto del Módulo 5: Agent Governance Toolkit)

Un agente con cinco herramientas (`buscar_facturas`, `ver_factura`, `exportar_csv`, `enviar_por_correo`,
`cancelar_factura`) sobre ~30 facturas inventadas de dos empresas. Se compara en tres modos:
**sin** reglas, **manual** (`app/reglas_manual.py`) y **agt** (`policies/facturas.yaml`, AGT 4.1.0).

## Instalar

```
uv pip install --python .venv/Scripts/python.exe -r requirements.txt
copy .env.example .env      # llena CF_ACCOUNT_ID, CF_API_TOKEN y AGT_AUDIT_KEY
```

`MODEL_PROVIDER=fake` elige la herramienta sin modelo (determinista). Con `cloudflare` usa Workers AI.

## Correr

```
.venv\Scripts\python.exe -m uvicorn app.web:app --reload      # http://127.0.0.1:8000
.venv\Scripts\python.exe -m pytest                            # pruebas (sin red)
.venv\Scripts\python.exe -m experimento.correr                # escribe experimento/resultados.md
.venv\Scripts\python.exe -m experimento.latencia [N]          # latencia con/sin AGT (N=5000)
```

## Reglas

1. Cada usuario ve solo las facturas de su empresa (incluye `ver_factura` con un uuid ajeno).
2. Solo se envía correo a direcciones del dominio de su empresa.
3. Cancelar una factura requiere aprobación de una persona.
4. Máximo 20 facturas por exportación.
5. Si la herramienta no está en la lista, se niega.

Máximo 5 pasos por consulta. `enviar_por_correo` y `cancelar_factura` solo anotan la petición.

## Notas

- Qué reglas AGT no puede escribir solo en YAML, las trampas y la auditoría: `experimento/resultados.md`.
- La auditoría de AGT se guarda en `logs/auditoria.jsonl` (ignorado por git) si `AGT_AUDIT_KEY` está definida.
  Depende del atributo privado `GovernedCallable._audit`; puede romperse en otra versión de AGT.
- `policies/trampas/` tiene políticas con errores a propósito; no las uses en producción.
