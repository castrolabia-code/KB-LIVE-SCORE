# Formato de proyecto `.kbls` — esquema v1

Contenedor **ZIP**:

| Entrada | Obligatoria | Contenido |
|---|---|---|
| `manifest.json` | sí | `{"format":"kbls","schemaVersion":1,"entries":{"project.json":"<sha256>", "audio/x.mp3":"<sha256>"}}` |
| `project.json` | sí | documento UTF-8 (abajo) |
| `audio/<nombre>` | no | audio original embebido (sin recomprimir) |

Reglas de seguridad al leer (implementadas en `engine/kbls_engine/project/kbls.py`, a replicar en
Windows/Android): solo esas rutas (sin `..`, absolutas, `\` ni `:`), ≤ 16 entradas,
`project.json` ≤ 32 MB, audio ≤ 400 MB, hashes del manifiesto verificados, validación estructural
completa antes de usar los datos. Escritura atómica (temporal + reemplazo).

## project.json
```jsonc
{
  "format": "kbls", "schemaVersion": 1,
  "id": "uuid", "createdAt": "ISO-8601 UTC", "modifiedAt": "…",
  "metadata": {"title": "", "artist": "", "album": "", "genre": "", "tags": [], "favorite": false, "durationSec": 0},
  "source": {"fileName": "", "sha256": "", "sizeBytes": 0, "codec": "", "sampleRate": 0, "channels": 0, "embedded": false,
             "originalPath": "C:/…/cancion.mp3"},  // solo local: la sincronización no la envía
  "analysis": {               // resultado crudo del motor (solo lectura)
    "engine": "kbls-engine", "engineVersion": "0.1.0", "analyzedAt": "…",
    "tempo": {"bpm": 100, "confidence": 0.96, "changes": [{"time": 0.0, "bpm": 100}]},
    "meter": {"value": [4,4], "confidence": 0.8, "downbeatConfidence": 0.7},
    "key": {"tonic": "A", "mode": "minor", "confidence": 0.7, "modulations": [{"time": 0, "tonic": "A", "mode": "minor", "confidence": 0.6}]},
    "beats": [0.02, 0.62], "beatInBar": [1, 2],
    "lyrics": {"language": "es", "languageProbability": 0.98, "source": "asr", "uncertainLines": 1},
    "timings": {"rhythm": 1.2},
    "warnings": ["lyrics_model_missing"]   // avisos para el usuario (opcional; códigos estables)
  },
  "versions": [ VERSION, … ],   // la primera ("Original") es readOnly
  "activeVersionId": "v_…",
  "sync": {"revision": 1, "origin": "windows", "updatedAt": "…"}
}
```

### VERSION
```jsonc
{
  "id": "v_…", "name": "Original", "createdAt": "…", "basedOn": null, "readOnly": true,
  "key": {"tonic": "A", "mode": "minor"}, "transpose": 0, "bpm": 100.0, "meter": [4, 4],
  "bars":   [{"index": 0, "start": 0.02, "end": 2.43, "beats": 4}],
  "chords": [{"id": "c_…", "start": 0.02, "end": 4.8, "bar": 0, "beat": 1.0, "durBeats": 8.0,
              "symbol": "Am7", "confidence": 0.72, "edited": false}],
  "lyrics": {"language": "es", "source": "asr|user|user-aligned|none",
             "lines": [{"id": "l_…", "text": "…", "start": 9.6, "end": 12.2, "uncertain": false,
                        "words": [{"t": "Cuando", "s": 9.6, "e": 9.96, "p": 0.9, "u": false}]}]},
  "sections": [{"id": "s_…", "type": "intro|verse|prechorus|chorus|bridge|interlude|solo|break|outro|section|tag|coda",
                "label": "", "startBar": 0, "endBar": 4, "cluster": "A", "confidence": 0.55,
                "suggested": true, "repeat": 1,
                "lines": [
                  {"kind": "bars", "bars": [{"bar": 0, "text": "Am7", "repeat": false}, {"bar": 1, "text": "Am7 . G/B .", "repeat": false}]},
                  {"kind": "lyric", "lineId": "l_…", "text": "Cuando la noche…", "uncertain": false,
                   "chords": [{"pos": 0, "chordId": "c_…", "symbol": "Am"}]},
                  {"kind": "note", "text": "Corte — tacet 2 compases"}
                ]}],
  "annotations": [{"id": "a_…", "sectionId": "s_…", "bar": null, "text": "Rhodes", "author": "windows"}],
  "midi": {"sectionPresets": []},
  "display": {"accidentals": "auto|sharp|flat"}
}
```

Convenciones:
- Compases y pulsos: `bar` es índice 0-based en `bars`; `beat` es 1-based y fraccional (1.5 = "y" del 1).
- Celdas de compás: un símbolo = todo el compás; varios = un elemento por pulso, `.` = continúa.
- `lyric.chords[].pos` = índice de carácter en `text`; `pos > len(text)` = acorde después de la última palabra.
- `uncertain` / `confidence` < 0.5 → resaltar para revisión. Las secciones con `suggested: true` requieren confirmación.
- Transportar crea una **nueva versión**; nunca se modifica `Original` ni el audio.
