# Inventario de dependencias y licencias

Regla: solo licencias permisivas (MIT, BSD, ISC, Apache-2.0) o LGPL con enlace
dinámico / proceso separado. **Prohibido** sin autorización: GPL, AGPL, CC BY-NC*.
Actualizar esta tabla al agregar cualquier dependencia (`python scripts/check_licenses.py` la verifica en CI).

## Motor (Python, `engine/`)

| Paquete | Licencia | Uso | Observaciones |
|---|---|---|---|
| numpy | BSD-3-Clause (+0BSD/MIT/Zlib en partes) | núcleo | |
| scipy | BSD-3-Clause | núcleo | |
| librosa | ISC | rasgos de audio, pulso | |
| numba / llvmlite | BSD-2 / BSD-2 + Apache-2.0 (LLVM) | dependencia de librosa | |
| scikit-learn, joblib, threadpoolctl | BSD-3-Clause | dependencia de librosa | |
| soundfile | BSD-3-Clause (libsndfile LGPL-2.1, DLL separada) | lectura WAV/FLAC/OGG/AIFF | |
| soxr | LGPL-2.1+ | remuestreo (vía librosa) | extensión dinámica reemplazable |
| pooch, lazy_loader, decorator, msgpack, platformdirs | BSD/Apache/MIT | dependencias de librosa | |
| faster-whisper | MIT | letras (opcional) | |
| ctranslate2 | MIT | inferencia Whisper | |
| av (PyAV) | BSD-3-Clause; incluye bibliotecas FFmpeg | dependencia de faster-whisper | **verificar** que las ruedas usadas traigan FFmpeg LGPL antes de distribuir |
| tokenizers, huggingface-hub | Apache-2.0 | dependencia de faster-whisper | descarga de modelos solo en instalación; `local_files_only=True` en ejecución |
| onnxruntime | MIT | dependencia de VAD de faster-whisper | |
| reportlab | BSD | PDF | |
| pypdf | BSD-3-Clause | Solo pruebas (lectura de texto de PDFs generados) | No se distribuye |
| mir_eval | MIT | solo pruebas | no se distribuye |
| pytest | MIT | solo pruebas | no se distribuye |

## Herramientas externas
| Componente | Licencia | Condición |
|---|---|---|
| FFmpeg | LGPL-2.1+ | distribuir **solo build LGPL** (sin `--enable-gpl`/`--enable-nonfree`) como `ffmpeg.exe` separado, con aviso y fuente/enlace al código |

## Modelos
| Modelo | Licencia | Estado |
|---|---|---|
| Whisper (tiny/base/small) convertidos a CTranslate2 | MIT | a descargar en instalación; pendiente de medición |
| madmom models | CC BY-NC-SA 4.0 | **excluido** |
| Essentia models | varias, muchas NC | **excluido** |
