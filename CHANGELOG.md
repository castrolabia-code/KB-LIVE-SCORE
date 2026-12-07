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
