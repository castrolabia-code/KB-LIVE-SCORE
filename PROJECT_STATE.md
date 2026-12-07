# Estado del proyecto — KB LIVE SCORE

Última actualización: 2026-12-07 · Versión motor: 0.1.0

## Resumen
| Fase | Estado |
|---|---|
| 0 Investigación y viabilidad | **En curso** — licencias auditadas, arquitectura decidida, PoC del motor funcionando; falta corpus real y medición de Whisper/Demucs/Beat This! |
| 1 Motor musical | **Parcial** — pipeline completo funcionando y probado con audio sintético |
| 2 Windows | Iniciada: núcleo TypeScript de transporte (`desktop/src/core`, 35 pruebas con los casos compartidos); UI Tauri no iniciada |
| 3 Biblioteca/repertorios | Parcial: PDF de repertorio (motor) listo; base de datos no iniciada |
| 4 Android | No iniciada |
| 5 Sincronización | Diseño (ADR-0003) |
| 6 MIDI | No iniciada |
| 7 Distribución | CI del motor (Linux + Windows); sin instaladores |

## Funciona y está probado (80 pruebas, `engine/tests`)
- Importación: MP3/WAV/FLAC/M4A/AAC/OGG/AIFF vía FFmpeg (fallback libsndfile), metadatos, SHA-256; el original no se modifica.
- Tempo, pulsos, downbeats, 4/4 · 3/4 · 6/8 (y 12/8 por subdivisión), cambios de tempo, corrección de octava.
- Acordes: 13 tipos × 12 + N.C., inversiones/bajos (C/E, D/F#), 9ª conservadora, confianza 0–1, compás y pulso de cada acorde.
- Tonalidad y modulaciones.
- Estructura por repetición; etiquetas sugeridas (intro/estrofa/pre/estribillo/puente/interludio/solo/final).
- Letras: adaptador faster-whisper (no ejecutado con modelo real aquí: sin acceso a Hugging Face), marcas de duda, alineación de letra del usuario.
- Documento: acordes sobre las palabras, secciones instrumentales en compases con `%`, varios acordes por compás.
- Transporte con enarmonía por tonalidad/preferencia (fixture compartido).
- Formato `.kbls` (ZIP + manifiesto + hashes), validación y protección (zip-slip, tamaño, corrupción), guardado atómico.
- Exportación TXT, ChordPro, JSON, PDF (canción y repertorio con índice interactivo, marcadores, numeración, tema claro/oscuro, columnas, tamaños).
- CLI con progreso JSONL, lotes, cancelación, recuperación de errores por archivo.

## Pendiente / limitaciones conocidas
- **Sin validación con música real** (no hay corpus autorizado). Las métricas sintéticas (~0.98 WCSR) NO representan mezclas reales.
- Whisper: medir WER y tiempos (tiny/base/small) en ES/EN cantado; separación de voz (Demucs) no integrada.
- Tonalidad ambigua en progresiones ii-V-I con dominantes secundarias.
- Novenas/oncenas/trecenas y acordes alterados: solo 9ª con umbral alto; resto no detectado.
- Cortes (breaks) no detectados automáticamente aún.
- Exportación PNG: pendiente (prevista vía render del PDF).
- Aplicaciones Windows y Android, biblioteca SQLite, editor, modo escenario, sincronización, MIDI: no iniciadas.
- KB ZONA: sin acceso al repositorio en esta sesión.

## Próximos pasos sugeridos
1. Conseguir 10–20 canciones autorizadas con referencias → `bench/evaluate.py --corpus`.
2. Medir faster-whisper en una máquina con acceso a modelos; integrar descarga de modelos en instalador.
3. Esqueleto Tauri + React (biblioteca, editor de versión, sidecar del motor) — Fase 2.
4. Esqueleto Android (lector `.kbls`, modo escenario) — Fase 4.
