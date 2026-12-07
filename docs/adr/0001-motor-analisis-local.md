# ADR-0001 — Motor de análisis local en Python, desacoplado de la interfaz

Estado: aceptado (2026-12-07)

## Contexto
El análisis musical depende de un ecosistema (librosa, faster-whisper, ONNX, Demucs)
que existe en Python. Debe correr offline en Windows x64 con 8 GB de RAM, sin GPU.

## Decisión
- `engine/` es un paquete Python (`kbls_engine`) con CLI (`kbls-engine analyze|export`) que emite
  progreso en JSON por línea. La app Windows lo ejecuta como **proceso auxiliar (sidecar)**
  empaquetado (Python embebido / PyInstaller). Cancelación por señal o por cierre de stdin.
- Cada etapa expone una interfaz estable (`RhythmResult`, `ChordEvent`, `KeyResult`, `Section`,
  `Transcriber`) para reemplazar implementaciones por modelos neuronales sin tocar el resto.
- Los modelos se cargan bajo demanda y se liberan (`gc`) entre etapas.
- Se excluyen componentes con licencias no comerciales (madmom models, Essentia AGPL).

## Consecuencias
+ Iteración rápida del motor y pruebas en CI Linux y Windows.
− El instalador incluye un runtime de Python (~150–250 MB sin modelos). A medir en Fase 7.
