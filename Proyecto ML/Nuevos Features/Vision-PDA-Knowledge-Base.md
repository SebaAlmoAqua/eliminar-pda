# Vision-PDA Knowledge Base

## Objetivo

Crear una base de conocimiento para que un agente de IA pueda comprender
el proyecto, las decisiones de diseño y el estado actual antes de
generar código.

## Estructura

``` text
knowledge/
├── README.md
├── PROJECT_MEMORY.md
├── ROADMAP.md
├── ARCHITECTURE.md
├── STATE_MACHINE.md
├── DATASET.md
├── DECISIONS.md
├── RESEARCH.md
├── EXPERIMENTS.md
├── BENCHMARKS.md
├── GLOSSARY.md
└── PROMPTS.md
```

## Filosofía

-   Documentar decisiones, no solo código.
-   Cada experimento debe ser reproducible.
-   Registrar hipótesis, resultados y conclusiones.
-   Mantener una memoria persistente del proyecto.

## Convenciones

Cada notebook debe contener:

1.  Objetivo
2.  Contexto
3.  Hipótesis
4.  Implementación
5.  Resultados
6.  Conclusiones
7.  Próximos pasos

## PROJECT_MEMORY.md

Actualizar al finalizar cada sesión:

-   Estado actual
-   Funcionalidades implementadas
-   Experimentos realizados
-   Problemas abiertos
-   Próximo objetivo

## DECISIONS.md

Registrar cada decisión con:

-   Contexto
-   Alternativas
-   Decisión
-   Justificación
-   Consecuencias

## RESEARCH.md

Para cada artículo:

-   Referencia
-   Resumen
-   Ideas clave
-   Aplicación al proyecto
-   Limitaciones

## EXPERIMENTS.md

Registrar:

-   Objetivo
-   Configuración
-   Código
-   Métricas
-   Resultados
-   Conclusión

## ROADMAP

Fase 1 - Coordenadas relativas - Logging - Allowlist Excel

Fase 2 - Template Matching - Detección HSV - Verificación visual

Fase 3 - OCR - Dataset - Benchmarks

Fase 4 - Detector de filas - CNN liviana - YOLO Nano (solo si es
necesario)

## Arquitectura

Excel ↓ Decision Engine ↓ Vision Layer ↓ Automation Layer ↓ Verification
Layer ↓ Logs

## Flujo de trabajo recomendado con IA

1.  Leer PROJECT_MEMORY.md
2.  Leer DECISIONS.md
3.  Leer ARCHITECTURE.md
4.  Revisar RESEARCH.md
5.  Implementar cambios
6.  Ejecutar experimentos
7.  Actualizar memoria y decisiones

## Objetivo final

Construir una base de conocimiento viva que permita a cualquier agente
de IA incorporarse al proyecto con contexto completo, evitando repetir
decisiones y acelerando el desarrollo del módulo de visión para
automatización PDA.
