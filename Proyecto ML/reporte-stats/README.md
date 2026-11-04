# reporte-stats — Reporte de Eliminaciones WA / WE (V2)

Reporte profesional que cruza la **demanda** (worklists WA/WE del ERP SAP) con el
**throughput** (eliminaciones reales del bot RPA) y produce visualizaciones para
jefaturas.

**SDD change**: `reporte-wa-we-matplotlib` (V2, Jul 2026). Esta versión
reemplaza inline a V1 (retenida como `reporte_stats_v1_svg.py`, invocable vía
`--renderer=svg`).

## Cambios principales V1 → V2

| Aspecto | V1 | V2 |
|---------|----|----|
| Día fuente | Prefijo `run_id` + carpeta `flujos/{fecha}/` | `Fecha de creación` (columna Excel, row-wise) |
| Clasificación WA/WE | Pertenencia a sets WA/WE por carpeta | `Tipo de documento` (columna Excel) |
| Renderer | SVG inline `altair` | matplotlib Agg + base64-PNG |
| Idioma | Inglés | Español completo |
| Layout | Tabla + gráfico | KPI strip 4 tarjetas + gráfico día + gráfico semana |
| Dry-run indicador | Badge amarillo ⚠️ al tope | Nota al pie `Opción (c)` honesta |
| `flujos/` estructura | `{fecha}/{WA,WE}.xlsx` obligatorio | Anárquico: `glob("flujos/**/*.xlsx")` |
| `--renderer` flag | No existía | `mpl` (default) / `svg` (V1 legacy) |

## Uso

```powershell
# Desde Proyecto ML\reporte-stats\
python reporte_stats.py
```

Sin argumentos usa defaults razonables. Opciones:

```
--logs-dir       Directorio con audit_*.jsonl     (default: ../logs)
--excels-glob    Glob de worklists WA/WE           (default: ../flujos/**/*.xlsx)
--out-dir        Directorio de salida              (default: .)
--renderer       mpl (V2 matplotlib) / svg (V1)   (default: mpl)
```

Ejemplo con paths explícitos:
```powershell
python reporte_stats.py --excels-glob "flujos/**/*.xlsx" --logs-dir logs --out-dir .
```

## Salidas

- **`reporte.html`** — primaria, autocontenida (CSS + base64-PNG charts embed,
  sin `<script>`, sin CDN, doble-click offline).
- **`reporte.xlsx`** — secundaria, 4 hojas: `Diario` / `Semanal` / `Mensual` /
  `Origen-Notas`.

## Columnas tabla diaria

```
fecha | demanda_wa | demanda_we | demanda_total | eliminados_wa | eliminados_we
| eliminados_total | pct_wa | pct_we | pct_total
```

## Porcentajes (% sobre total general)

Cada porcentaje se calcula sobre la **demanda total (WA+WE)**, no sobre el subtipo individual.

- `pct_total` = (eliminados_wa + eliminados_we) / (demanda_wa + demanda_we) × 100
- `pct_wa` = eliminados_wa / (demanda_wa + demanda_we) × 100
- `pct_we` = eliminados_we / (demanda_wa + demanda_we) × 100

## Semántica clave

- **Día canónico** = `Fecha de creación` del worklist Excel (columna 0,
  datetime), **NO** el nombre de carpeta. Un Excel con filas de varias fechas
  produce una fila por día en el reporte.
- **WA/WE** = `Tipo de documento` (columna 3 del Excel).
- **Dedup demanda**: misma `Operación PDA` en múltiples Excels → se conserva la
  `Fecha de creación` más temprana.
- **Dedup throughput**: último estado por `(run_id, op)` — un op puede
  `skip→voided` en la misma corrida.
- **`status == "ok"` se trata como `voided`**.
- **Eliminaciones**: resultado del cruce entre worklist Excel y logs del bot RPA.
  Solo se reportan WA y WE eliminados. Ops sin clasificar (orphan voided) se
  incluyen en `eliminados_total` si existen, sin discriminar por tipo.

## 🧾 Nota dry-run (Opción c)

> **Nota sobre datos:** Los conteos de eliminaciones reflejan operaciones donde
> el bot intentó la anulación en SAP. Si `correr-dia.ps1` se ejecutó sin la
> bandera `-Live`, el bot operó en modo simulado (detectó, clasificó e intentó
> void, pero no confirmó ni persistió en SAP). A partir del 26-jul-2026 existe
> un piloto live confirmado con 4 eliminaciones reales. Para confirmar el
> estado exacto de cada corrida, revisar `logs/result_*.json` →
> `"live": true/false`.

## Idempotencia

Re-ejecutar sobre inputs idénticos produce **bytes idénticos** en `reporte.html`
y `reporte.xlsx` (SHA256 verificado). Sin timestamps de runtime, sin IDs
aleatorios. matplotlib `metadata={'Software': None}` + openpyxl
`_patch_core_xml`.

## Dependencias

```
pandas, openpyxl, matplotlib>=3.7,<4.0
```

Instalar: `pip install -r requirements.txt`

## Tests

Desde `Proyecto ML\`:

```powershell
python -m pytest tests/test_reporte_stats_readers_aggregators.py `
              tests/test_reporte_stats_join_edges.py `
              tests/test_reporte_stats_rollups_renderers.py -v
```

35 tests, cubren lectores V2, agregación, join, rollups, renderers, e idempotencia.

## 🗑️ Deprecación V1

`reporte_stats_v1_svg.py` es el V1 congelado (commit `5d41e8c`). Se mantiene
como hot-swap vía `--renderer=svg`. No recibe mejoras. Será eliminado en V3.

## Pre-presentación

Antes de generar el reporte para jefatura, asegurar que:

1. Los Excels del período están accesibles por el glob (`flujos/**/*.xlsx`).
2. `logs/audit_*.jsonl` del período existen.
3. Para un período sin datos: `reporte.html` muestra "sin datos" en gráficos y
   tablas vacías — no es error, es comportamiento esperado.

## Trigger conditions para escalar (no-blockers)

- >30 días de historia **o** >50 audit files/día → cache DuckDB/parquet incremental.
- Licencia Power BI concedida → exportar a `.pbix`.
- Piloto live consolidado ≥4 semanas → simplificar o remover nota dry-run.
- Consumo multi-usuario/planta → FastAPI + DuckDB o scheduler.
