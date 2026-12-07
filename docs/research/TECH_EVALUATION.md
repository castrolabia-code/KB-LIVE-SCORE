# Evaluación tecnológica — Fase 0

Fecha: 2026-12-07 · Estado: **inicial**. Las licencias se verificaron leyendo el
archivo LICENSE de cada repositorio (rama principal) y los metadatos de los
paquetes instalados. La calidad sobre música real **todavía no fue medida**
(no hay corpus real autorizado en el repositorio — ver `engine/bench/README.md`).

## 1. Licencias verificadas

| Proyecto | Código | Modelos / datos | ¿Uso comercial cerrado? | Decisión |
|---|---|---|---|---|
| MTG/essentia | **AGPL-3.0** (licencia comercial aparte) | modelos con licencias propias (muchos CC BY-NC-SA) | No sin licencia comercial | **Excluido** |
| librosa | ISC | — | Sí | **Adoptado** (rasgos, pulso base) |
| openai/whisper | MIT | pesos MIT | Sí | Modelos usados vía faster-whisper |
| SYSTRAN/faster-whisper | MIT (+ CTranslate2 MIT) | conversiones CT2 de Whisper (MIT) | Sí | **Adoptado** (letras) |
| m-bain/whisperX | BSD-2 | alineación: modelos wav2vec2 de terceros (licencias variadas); diarización pyannote con condiciones de uso en HF | Revisar caso a caso | No adoptado aún; faster-whisper ya da marcas por palabra |
| facebookresearch/demucs | MIT (pesos MIT) | — | Sí | Candidato (separación de voz, fase 1b). **Repositorio no mantenido** (README del autor); fork adefossez/demucs |
| FFmpeg | LGPL-2.1+ (partes GPL opcionales) | — | Sí, con build **LGPL** como ejecutable separado | **Adoptado** como proceso externo; prohibido distribuir builds GPL (`--enable-gpl`) |
| ChordPro (Perl) | Artistic-2.0 | — | — | Solo se usa el **formato**; exportador propio |
| Tauri | MIT / Apache-2.0 | — | Sí | Recomendado para Windows (ADR-0002) |
| CPJKU/madmom | código BSD | **modelos CC BY-NC-SA 4.0** (no comercial) | **No** | **Excluido** (afecta también a all-in-one, que depende de madmom) |
| CPJKU/beat_this | MIT | checkpoints descargados de servidor JKU (licencia de pesos a confirmar) | Probable | Candidato para reemplazar el rastreador de pulsos |
| mir-aidj/all-in-one | MIT | depende de madmom + NATTEN | No (por madmom) | Excluido |
| jayg996/BTC-ISMIR19 | MIT | pesos entrenados con datasets con derechos (Isophonics/Billboard) — riesgo | Revisar | Candidato a evaluación, no integrado |
| spotify/basic-pitch | Apache-2.0 | incluidos, Apache-2.0 | Sí | Candidato (bajo/inversiones, MIDI futuro) |
| mir_eval | MIT | — | Sí | Solo pruebas/benchmark |
| ReportLab (open source) | BSD | — | Sí | **Adoptado** (PDF) |
| soxr (python) | LGPL-2.1+ | — | Sí (enlace dinámico, reemplazable) | Indirecta vía librosa; documentado |

Inventario completo de dependencias: [`../LICENSES.md`](../LICENSES.md).

## 2. Arquitectura de análisis elegida (v0.1)

Motor 100 % local, sin GPU, con interfaces reemplazables:

| Etapa | Implementación v0.1 | Reemplazo previsto si las pruebas reales lo exigen |
|---|---|---|
| Decodificación | FFmpeg (proceso) → mono 22 050 Hz float32; fallback libsndfile | — |
| Pulso/tempo | librosa (onset + programación dinámica) + tempo local acotado a la octava + corrección de octava + extrapolación de pulsos iniciales | Beat This! (MIT) exportado a ONNX |
| Métrica / downbeat | heurística propia: acentos de graves + cambio armónico + onset; 3/4 vs 6/8 a nivel de corchea | modelo de downbeat (Beat This! entrega downbeats) |
| Acordes | croma CQT (HPSS) + plantillas de 13 tipos × 12 + Viterbi con transiciones dependientes de la métrica; 9ª y bajo alternativo solo con evidencia fuerte | modelo neuronal (BTC u otro entrenado con datos licenciables) |
| Tonalidad | perfiles Krumhansl-Kessler (croma + histograma de acordes) + cadencias + ajuste diatónico; modulaciones por Viterbi sobre ventanas de compases | — |
| Estructura | repeticiones exactas de secuencias de acordes (franjas diagonales) + cambios de energía y de presencia vocal; frases de 4/8 compases; etiquetas siempre "sugeridas" | — |
| Letras | faster-whisper (CPU int8, VAD, marcas por palabra) + alineación de letra del usuario | separación de voz previa (Demucs) para mejorar el ASR |

## 3. Resultados medidos (corpus sintético, Linux, 4 vCPU)

`python engine/bench/evaluate.py` — audio sintetizado con verdad exacta (NO representa música real):

| canción | BPM ok | métrica ok | beat F | downbeat F | WCSR majmin | WCSR séptimas | RTF |
|---|---|---|---|---|---|---|---|
| pop 100 | ✔ | ✔ | 0.997 | 0.987 | 0.989 | 0.989 | 0.055 |
| balada 68 | ✔ | ✔ | 1.000 | 1.000 | 0.994 | 0.994 | 0.044 |
| rock 140 | ✔ | ✔ | 0.997 | 0.987 | 0.985 | 0.985 | 0.043 |
| vals 3/4 | ✔ | ✔ | 0.992 | 0.974 | 0.981 | 0.981 | 0.045 |
| jazz ii-V-I | ✔ | ✔ | 0.988 | 0.977 | 0.980 | 0.980 | 0.040 |
| folclore 6/8 | ✔ | ✔ | 0.981 | 0.963 | 0.984 | 0.984 | 0.041 |
| cambio de tempo | (2 tramos detectados) | ✔ | 0.994 | 0.978 | 0.991 | 0.991 | 0.041 |
| inversiones/extensiones | ✔ | ✔ | 0.994 | 0.978 | 0.988 | 0.989 | 0.042 |

RTF = tiempo de proceso / duración (sin letras). RAM pico del proceso de benchmark ≈ 0.7 GB.

Errores conocidos encontrados por el banco:
- **Tonalidad** del caso jazz ii-V-I con vueltas (A7→Dm7, Em7b5-A7-Dm7) se estima en Re menor (referencia: Do mayor). Ambigüedad real; queda como limitación.
- Las **novenas** no se detectan en el caso sintético (umbral conservador: se prefiere `Cmaj7` a inventar `Cmaj9`).
- `Am/G` se reporta como `Am7` (mismo conjunto de notas).

**Interpretación honesta**: el audio sintético es mucho más fácil que una mezcla real
(voces, reverberación, distorsión, percusión densa). Para música real se espera
WCSR majmin en el rango típico de métodos con plantillas (~0.6–0.75 según la
literatura MIREX) — debe **medirse** con el corpus real antes de declarar el
objetivo de ahorro de 80–90 %.

## 3b. Primera canción real (aportada por el usuario, 2026-12-07)
"Luna Roja" (Sabor Canela y un Poquito de Café), MP3 3:15. **No se incluye en el repositorio**
(distribución comercial). **Sin cifrado de referencia**: lo siguiente es observación, no una métrica.

| aspecto | antes | después de la corrección |
|---|---|---|
| tempo | 185 BPM (×2 erróneo), confianza 0.59, 5 "cambios de tempo" falsos | **89.4 BPM** estable, confianza 0.88 (coincide con tempograma, rastreo y tempo percusivo: 89.1) |
| confianza de downbeat | 0.08 | 0.37 |
| tonalidad | Si♭ mayor (0.44) | Sol menor (0.57) — relativa; a confirmar con referencia |
| acordes | — | núcleo diatónico plausible (Cm7, Gm7, B♭maj7, Dm7, E♭maj7) |
| tiempo de análisis | 22 s (RTF 0.11, sin letra) | igual |

Problemas que siguen visibles (requieren el cifrado real para corregir sin adivinar):
- exceso de bajos "slash" y de séptimas; algunos acordes cromáticos sospechosos (D♭m7, G♭maj7);
- cambios de acorde demasiado frecuentes (ritmo armónico cortado);
- confianza de acordes descalibrada (mediana 0.11: casi todo queda marcado para revisar);
- la estructura no detecta repeticiones (todo "estrofa");
- probable influencia de la voz en el croma → separación de fuentes (Demucs, MIT) a evaluar.

Causa del error de tempo: la prueba de subdivisión confundía contratiempos fuertes con pulsos.
Ahora el doble tempo solo se acepta si el rastreador se engancha a él (±3 %) sin perder regularidad
(`_accept_double`, prueba de regresión con los valores medidos).

## 4. Pendiente de Fase 0
- Corpus real autorizado (pop, rock, balada, folclore, cuarteto, tango, jazz, instrumental) con referencias humanas.
- Medir faster-whisper (tiny/base/small int8) en voz cantada ES/EN: WER y tiempo en equipo de 8 GB. En este entorno de CI la red a Hugging Face está bloqueada: el adaptador está implementado y probado con un transcriptor simulado.
- Evaluar Beat This! (ONNX) y Demucs (htdemucs) en tiempo/RAM en CPU.
- Validación en Windows real (CI `windows-latest` cubre el motor; la app aún no existe).
