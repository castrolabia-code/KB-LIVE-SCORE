# Banco de pruebas musical

```bash
python bench/evaluate.py                      # corpus sintético (verdad exacta, en CI)
python bench/evaluate.py --corpus /ruta/corpus # corpus real con referencias humanas
```

## Corpus real (pendiente — requiere material autorizado)
Colocar en `bench/corpus_private/` (ignorado por git) **solo** audio propio, de la banda,
o con licencia que permita este uso. Por cada canción:

- `cancion.mp3|wav|flac|…`
- `cancion.chords.lab` — `inicio fin acorde` por línea (cifrado americano `Am7`, `C/E` o Harte `A:min7`), `N` = sin acorde
- `cancion.beats.txt` — `tiempo nº_de_pulso_en_compás` por línea
- `cancion.sections.lab` — `inicio fin etiqueta`
- `cancion.lyrics.txt` — letra de referencia (para WER)

Géneros objetivo: pop, rock, balada, folclore, cuarteto, tango, jazz, instrumental, con cambios de
tempo, modulaciones, acordes complejos y métricas distintas.

Métricas: WCSR (mir_eval, majmin/séptimas), segmentación de acordes, F de pulsos y downbeats,
BPM/métrica correctos, tiempo de proceso (RTF) y RAM pico. Métrica principal del producto:
**minutos de corrección manual por canción** (se registrará desde el editor en Fase 2).
