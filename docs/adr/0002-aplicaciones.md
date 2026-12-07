# ADR-0002 — Windows: Tauri + React/TypeScript · Android: Kotlin + Compose

Estado: propuesto (a confirmar con prototipo en Fase 2/4)

- **Windows**: Tauri 2 (Rust, MIT/Apache) con WebView2 + React/TypeScript. Instalador NSIS/MSI
  (`KB_LIVE_SCORE_Setup.exe`) y ZIP portable. Rust gestiona: biblioteca SQLite, sidecar del motor,
  servidor de sincronización (TLS), audio (reproducción con WebAudio en la UI; time-stretch sin cambio
  de tono vía WebAudio/`playbackRate` + `preservesPitch`, a validar).
- **Android**: Kotlin + Jetpack Compose, Room (SQLite). Solo visualización/escenario, sin IA.
- **Lógica compartida** (transporte, maquetación de acordes): implementada una vez por plataforma
  pero validada con los mismos casos `spec/fixtures/*.json` (Python es la referencia).
