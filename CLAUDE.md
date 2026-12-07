# KB LIVE SCORE — instrucciones esenciales (CASTRO LABS)

Producto: de un audio a un cifrado americano editable (letra, acordes, compases, secciones),
repertorios, PDF, Android en vivo. Windows = análisis/edición; Android = visualización offline.

## Estructura
- `engine/` — motor Python `kbls_engine` (CLI `kbls-engine`). Referencia de toda la lógica musical.
  - `theory/chords.py` transporte (referencia; casos compartidos en `spec/fixtures/transpose_cases.json`)
  - `analysis/` rhythm · harmony · key · structure — `lyrics/` faster-whisper + alineación
  - `chart/layout.py` acordes sobre letra / rejilla de compases — `export/` txt, chordpro, pdf
  - `project/kbls.py` formato `.kbls` (ver `spec/kbls-format.md`) — `pipeline.py` orquestador
  - `testing/synth.py` audio sintético con verdad exacta — `bench/evaluate.py` métricas
- `docs/` investigación, ADRs, licencias. `PROJECT_STATE.md` = estado real (actualizar siempre).

## Comandos
```bash
cd engine && pip install -e ".[dev,lyrics]"
python -m pytest -q            # ~50 s
python bench/evaluate.py        # métricas sintéticas
ruff check kbls_engine tests bench --select F,E9
```

## Reglas
- No inventar resultados: extensiones/bajos solo con evidencia; letras dudosas se marcan, no se completan.
- Secciones: etiquetas = sugerencias (`suggested: true`).
- Licencias: nada GPL/AGPL/NC (Essentia y modelos de madmom excluidos). Registrar en `docs/LICENSES.md`.
- Linux ≠ Windows/Android: no declarar validado en una plataforma sin probar en ella.
- Commits por funcionalidad; actualizar PROJECT_STATE.md y CHANGELOG.md.
- Pedir autorización para gastos, licencias incompatibles o cambios de alcance.
