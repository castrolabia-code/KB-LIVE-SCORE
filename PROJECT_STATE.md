# Estado del proyecto — KB LIVE SCORE

Última actualización: 2026-12-07 · Versión motor: 0.1.0

## Resumen
| Fase | Estado |
|---|---|
| 0 Investigación y viabilidad | **En curso** — licencias auditadas, arquitectura decidida, PoC del motor funcionando; falta corpus real y medición de Whisper/Demucs/Beat This! |
| 1 Motor musical | **Parcial** — pipeline completo funcionando y probado con audio sintético |
| 2 Windows | **Parcial** — app Tauri 2 + React funcionando en Linux (ventana real + IPC probados); en Windows solo compila en CI: **sin validar en Windows real** y sin motor empaquetado |
| 3 Biblioteca/repertorios | **Parcial** — biblioteca SQLite+FTS5 (5000 canciones probadas), repertorios con tandas y versión por canción, PDF de repertorio |
| 4 Android | No iniciada |
| 5 Sincronización | Diseño (ADR-0003) |
| 6 MIDI | No iniciada |
| 7 Distribución | CI motor + escritorio (Linux + Windows); instalador NSIS/MSI de **prueba** sin firmar como artefacto de CI (no es versión publicada) |

## Motor — funciona y está probado (82 pruebas, `engine/tests`)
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
- CLI con progreso JSONL, lotes, cancelación, recuperación de errores por archivo; nunca sobrescribe un proyecto existente.
- `export-setlist`: PDF de repertorio desde una especificación JSON (versión por canción, tandas, tema, tamaño de página).
- Si se pide letra sin modelo instalado, el proyecto lo declara (`analysis.warnings: ["lyrics_model_missing"]`) y la app lo muestra.

## Aplicación Windows (`desktop/`) — estado verificado
Probado **en Linux** (no equivale a Windows):
- Núcleo Rust `kbls-core` (11 pruebas): paquetes `.kbls` compatibles con el motor, biblioteca SQLite con búsqueda
  sin tildes y filtros, 5000 canciones, repertorios, ejecutor del motor con progreso/cancelación, errores visibles.
- Comandos Tauri por IPC con el runtime simulado (4 pruebas): biblioteca, guardar/validar proyecto, repertorios,
  papelera (no se borra definitivamente), análisis con canal de progreso, exportación con el motor real.
- Interfaz (45 pruebas de lógica + prueba de interacción en navegador): edición de acordes/compases/letra en línea,
  rechazo de acordes inválidos, deshacer/rehacer, primera edición crea la versión "Editada" (el Original queda
  intacto), transporte a nueva versión, secciones (tipo, confirmar sugerencia, repetir, mover, dividir, unir, notas),
  autoguardado + copia de recuperación, repertorios (crear, arrastrar, tandas, actual/siguiente, versión por canción).
- Ventana real (WebKitGTK, depuración y release con CSP): carga de biblioteca, apertura de proyecto, audio embebido
  servido por el protocolo `asset` (duración leída), edición con autoguardado verificada en el archivo `.kbls`.

**No verificado / pendiente en la app:**
- **Windows real** (WebView2): CI compila y prueba en `windows-latest`, pero nadie abrió la app en Windows todavía.
- Reproducción de audio: en Linux no reproduce (falta el complemento GStreamer de Tauri para `asset://`); en Windows sin probar.
- Motor empaquetado (Python 3.12.10 embebible + FFmpeg n9.1 LGPL) en el instalador de CI: **verificado en
  `windows-latest`** (2026-12-07): MP3 → análisis (100.0 BPM exacto) → PDF con el paquete; instalación silenciosa en
  `%LOCALAPPDATA%\KB LIVE SCORE` y análisis/PDF desde la carpeta instalada. Motor = 607 MB sin comprimir
  (reducir tamaño: pendiente). Sigue sin
  probarse abriendo la app en un PC Windows real. Letras (faster-whisper) aún no incluidas en el instalador.
- Modelo Whisper: la app lo busca en `%APPDATA%/com.castrolabs.kblivescore/models/whisper` o `KBLS_WHISPER_MODEL`; sin instalador de modelos.
- Importación por diálogo/arrastrar y exportación por diálogo de guardado: cubiertas por pruebas de comandos, no por clic en la ventana.
- Firma de código, detección automática de idioma de la UI en Windows, opciones de diseño PDF en la UI, PNG.

## Pendiente / limitaciones conocidas
- **Validación real mínima**: 1 canción real sin cifrado de referencia (ver TECH_EVALUATION §3b); reveló y se corrigió un error de tempo ×2; acordes/estructura aún débiles en mezcla real. Las métricas sintéticas (~0.98 WCSR) NO representan mezclas reales.
- Whisper: medir WER y tiempos (tiny/base/small) en ES/EN cantado; separación de voz (Demucs) no integrada.
- Tonalidad ambigua en progresiones ii-V-I con dominantes secundarias.
- Novenas/oncenas/trecenas y acordes alterados: solo 9ª con umbral alto; resto no detectado.
- Cortes (breaks) no detectados automáticamente aún.
- Exportación PNG: pendiente (prevista vía render del PDF).
- Android, modo escenario, sincronización, MIDI: no iniciados.
- KB ZONA: sin acceso al repositorio en esta sesión.

## Próximos pasos sugeridos
1. Conseguir 10–20 canciones autorizadas con referencias → `bench/evaluate.py --corpus`.
2. Medir faster-whisper en una máquina con acceso a modelos; integrar descarga de modelos en instalador.
3. Probar el instalador de CI en un Windows 10/11 real (ver lista arriba) y empaquetar el motor.
4. Esqueleto Android (lector `.kbls`, modo escenario) — Fase 4.
