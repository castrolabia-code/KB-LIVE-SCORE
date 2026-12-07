# KB LIVE SCORE
**CASTRO LABS — De la canción al escenario.**

Herramienta para músicos: importa una canción y genera un cifrado americano editable
(letra, acordes, compases, tempo, tonalidad y estructura), arma repertorios, exporta PDF
y lo lleva al escenario en Android.

> Estado: desarrollo temprano. El **motor de análisis** funciona y está probado; las aplicaciones
> La app Windows funciona en desarrollo pero **no está validada en Windows real**; Android no existe aún. Ver [PROJECT_STATE.md](PROJECT_STATE.md).

## Motor (Windows / Linux, Python ≥ 3.12, FFmpeg en el PATH)
```bash
cd engine
pip install -e ".[pdf,lyrics]"
kbls-engine analyze cancion.mp3 -o proyectos/ --whisper-model RUTA_MODELO_CT2 --language es
kbls-engine export proyectos/cancion.kbls --format pdf -o cancion.pdf
kbls-engine export proyectos/cancion.kbls --format chordpro --transpose -2 -o cancion.cho
```
Sin `--whisper-model` (o con `--no-lyrics`) se generan acordes y compases sin letra; con
`--lyrics-file letra.txt` se alinea una letra propia.

Documentación: [investigación](docs/research/TECH_EVALUATION.md) · [licencias](docs/LICENSES.md) ·
[formato .kbls](spec/kbls-format.md) · [ADRs](docs/adr/).

## App de escritorio (desarrollo)
Requisitos: Node 22, Rust estable, el motor instalado (`pip install -e "engine[pdf]"`); en Linux, WebKitGTK 4.1.
```bash
cd desktop && npm ci
npm run tauri dev        # app completa (usa KBLS_PYTHON o python del PATH como motor)
npm run dev              # solo interfaz en el navegador (modo demostración, sin análisis ni exportación)
npm test && (cd core-rs && cargo test) && (cd src-tauri && cargo test)
```
Variables: `KBLS_LIBRARY` (carpeta de la biblioteca; por defecto `Documentos/KB LIVE SCORE`),
`KBLS_PYTHON` / `KBLS_ENGINE` (motor), `KBLS_WHISPER_MODEL` (carpeta de un modelo faster-whisper),
`KBLS_TEST_PYTHON` (activa pruebas de integración con el motor real).
