# KB LIVE SCORE
**CASTRO LABS — De la canción al escenario.**

Herramienta para músicos: importa una canción y genera un cifrado americano editable
(letra, acordes, compases, tempo, tonalidad y estructura), arma repertorios, exporta PDF
y lo lleva al escenario en Android.

> Estado: desarrollo temprano. El **motor de análisis** funciona y está probado; las aplicaciones
> Windows y Android todavía no existen. Ver [PROJECT_STATE.md](PROJECT_STATE.md).

## Motor (Windows / Linux, Python ≥ 3.10, FFmpeg en el PATH)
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
