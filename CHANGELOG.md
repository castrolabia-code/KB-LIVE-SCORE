# Changelog
Formato: [Keep a Changelog](https://keepachangelog.com/es-ES/1.1.0/) · Versionado semántico.

## [Unreleased]
### Added
- Motor `kbls-engine` 0.1.0: importación de audio, tempo/pulsos/métrica/downbeats, acordes con inversiones,
  tonalidad y modulaciones, estructura sugerida, adaptador de letras (faster-whisper) y alineación de letras del usuario.
- Documento de cifrado (acordes sobre letra, compases instrumentales), transporte con enarmonía.
- Formato `.kbls` v1 con validación y protección; exportación TXT, ChordPro, JSON y PDF (canción y repertorio).
- Banco de pruebas sintético, 80 pruebas automáticas, CI Linux + Windows, verificación de licencias.
- Investigación tecnológica, inventario de licencias, ADR 0001–0003.
- `desktop/`: núcleo TypeScript de transporte validado con `spec/fixtures/transpose_cases.json`; CI Linux + Windows.
- `desktop/core-rs`: paquetes `.kbls`, biblioteca SQLite (FTS5), repertorios, ejecutor del motor.
- `desktop/src-tauri` + React: biblioteca, editor de cifrado, versiones, transporte, reproductor con bucle y
  velocidad, cola de importación, repertorios con tandas y versión por canción, exportaciones; ES/EN; paleta CASTRO LABS.
- Motor: comando `export-setlist`; opciones de PDF (tema, página, columnas, tamaño) en la CLI; `source.originalPath`;
  aviso `lyrics_model_missing`.
- Instalador de prueba con motor incluido (Python embebible PSF + FFmpeg LGPL verificado), prueba de
  humo e instalación silenciosa en CI.
- CI de escritorio: pruebas Rust (con motor real) y artefacto de instalador Windows **de prueba**, sin firmar.
### Fixed
- Windows: "Motor: OSError: [Errno 22] Invalid argument" al importar un archivo con acentos (p. ej. "Café").
  El motor empaquetado (-I) escribía en cp1252 y la app dejaba de leer ante bytes no UTF-8. Ahora: salida JSON en
  ASCII, stdio UTF-8 forzado (-X utf8), lectura tolerante en la app y mensajes de error con la ubicación.
- Tempo duplicado por error en temas con contratiempos fuertes (caso real: 185 → 89 BPM).
- El análisis ya no sobrescribe un `.kbls` existente con el mismo nombre (crea "nombre (2).kbls").
