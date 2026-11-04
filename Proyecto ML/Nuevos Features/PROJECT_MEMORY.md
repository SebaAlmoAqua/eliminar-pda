# Project Memory — pda_vision

> Este archivo resume el estado real del proyecto. Se actualiza al final de cada sesión.
> Cualquier agente de IA: leé esto antes de proponer cambios de arquitectura o repetir research ya hecho.

## Qué es esto

Módulo de percepción visual para la automatización de anulación de operaciones PDA.
El módulo **solo percibe** (rojo/verde, ubicación de botones). La decisión de negocio
("¿anular o no?") vive en el allowlist de Excel + el controller, no acá.

## Implementado hoy (2026-07-24)

- `classify_color(crop_bgr)` — clasifica un crop en rojo/verde/desconocido vía HSV, con
  umbral de confianza mínima (nunca adivina si no está seguro).
- `locate_template(haystack_bgr, template_bgr)` — ubica un botón por template matching
  probando múltiples escalas (para tolerar cambios de tamaño de ventana/DPI).
- `nbs/00_core.ipynb` — implementación (`classify_color`, `locate_template`) → se exporta
  automáticamente a `pda_vision/core.py` con `nbdev-export`. No se edita `core.py` a mano.
- `nbs/01_architecture.ipynb` — por qué está estructurado así: niveles, contrato entre módulos,
  máquina de estados del controller, y mapeo tentativo contra los 4 módulos reales del harness.
- `nbs/02_research.ipynb` — fuentes reales (con URL) detrás de cada decisión técnica: UiPath AI
  Computer Vision, PyAutoGUI+OpenCV, multi-scale template matching, better-template-matching,
  Robocorp RPA Framework. Incluye un riesgo no contemplado todavía: si SAP cambia de tema
  claro/oscuro, los umbrales HSV calibrados dejan de servir.
- Tests embebidos como `assert` en la notebook, corren con `nbdev-test`.

## Decisiones tomadas y por qué

- **Arquitectura en niveles** (reglas → CV clásica → ML liviano), descartando LLM-por-frame
  y RL como primer paso: el problema es de percepción simple (color, ubicación), no justifica
  un modelo pesado todavía.
- **HSV en vez de RGB** para clasificar color: el matiz es estable ante cambios de brillo.
- **Template matching multi-escala** en vez de un solo tamaño fijo: un botón a tamaño fijo
  se rompe con resize de ventana o escalado de DPI.
- **Documentación como notebooks + nbdev**, un único `PROJECT_MEMORY.md` (no una carpeta
  `knowledge/` con 15-20 archivos): se decidió no crear documentación de decisiones, research
  o benchmarks que todavía no existen — se agrega contenido cuando hay algo real que documentar,
  no antes.

## Implementación real (harness aparte)

Hay un agente trabajando en un harness separado que ya construyó 4 módulos de auto-aprendizaje
sobre el proyecto real, con **270 tests pasando y 80% de cobertura (+3%)**:

| Módulo | Archivo | Función |
|---|---|---|
| ColorProfile | `run_void.py` | Aprende colores rojo/verde de SAP |
| LayoutLearner | `bot/layout_learner.py` | Calibra coordenadas SAP al inicio |
| StateClassifier | `bot/state_classifier.py` | Detecta popups y estados |
| TimingProfile | `bot/timing_profile.py` | Ajusta tiempos según respuesta SAP |

**Importante:** este `pda_vision/` (notebook + `classify_color`/`locate_template`) es un
scaffold de exploración hecho en paralelo, **no la implementación real del proyecto**.
`ColorProfile` en `run_void.py` probablemente ya resuelve lo mismo que `classify_color` acá
— antes de integrar, hay que revisar `run_void.py` para no duplicar lógica ni introducir un
enfoque en conflicto con el que ya está probado con 270 tests. `locate_template` (multi-escala)
podría ser un complemento útil a `LayoutLearner` si ese módulo no maneja resize/DPI todavía,
pero eso también hay que confirmarlo contra el código real antes de tocar nada.

## Hallazgo importante

`cv2.TM_CCOEFF_NORMED` da falsos positivos (score 1.0) sobre regiones perfectamente planas
(varianza 0) — división degenerada. Si el botón real "Anular" resulta ser de color sólido sin
borde sobre fondo uniforme, puede dar matches falsos. Ver detalle en `nbs/00_core.ipynb`,
sección "Hallazgo real".

## Pendiente

- **Bloqueado hasta ver el código real:** integrar `classify_color`/`locate_template` con
  `ColorProfile` (`run_void.py`) y `LayoutLearner` (`bot/layout_learner.py`) sin duplicar ni
  romper los 270 tests existentes. Necesita revisar esos archivos primero, no adivinar la
  integración.
- Reemplazar los crops/templates sintéticos por capturas reales de `_eda_profile/iter/`.
- Calibrar `RED_RANGES` / `GREEN_RANGE` con el histograma real de los íconos (no a ojo) —
  puede que esto ya esté resuelto por `ColorProfile`, a confirmar.
- Confirmar si el botón "Anular" real es de color sólido (revisar el hallazgo de arriba).
- Evaluar OCR (EasyOCR vs Tesseract) para leer el título/código — todavía no se probó nada,
  no hay comparación real que documentar aún. Puede que `StateClassifier` ya cubra parte de esto.
- Confirmar si SAP puede cambiar de tema claro/oscuro — si puede, los umbrales HSV calibrados
  en un tema dejan de servir en el otro (riesgo detectado en `02_research.ipynb`, fuente Robocorp).

## Próximo paso

Conseguir 2-3 capturas reales del PDA (fila roja, fila verde, botón Anular) para reemplazar
los sintéticos y calibrar los umbrales HSV con datos reales.
