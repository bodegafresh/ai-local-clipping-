# Validación de B10

El baseline es `7a3145ad95f18b57264c305d6422fed471167651`. La primera ejecución del baseline falló al importar OpenCV. Con OpenCV en un entorno virtual y usando Python 3.12 y FFmpeg 7.1.6, el mismo commit pasó 173 pruebas unitarias y 2 de integración.

```bash
python -m unittest discover -s tests -v
python -m unittest discover -s tests/integration -v
```

La entrega pasó **181 pruebas unitarias y 9 de integración**. Las pruebas de B10 usan videos generados con FFmpeg, transcripciones controladas y un cliente simulado o sin Ollama. El conjunto cubre cortes con protección de voz y visual, intervalos remapeados, edición local supervisada, archivos sin audio, selección de fuentes, recuperación y actualización de copy. Las pruebas con publicaciones reales y modelos instalados son manuales.

## Benchmark reproducible

Desde el checkout, con una grabación que tengas permiso de procesar y un JSON existente de transcripción:

```bash
python -m benchmarks.source_edit ./grabacion.mp4 \
  --transcript ./transcripcion.json --out ./resultado-benchmark --clip
```

El benchmark ejecuta cada perfil con una carpeta nueva y una segunda corrida con `--resume`. El argumento `--model` se puede repetir con nombres Ollama locales. `--budget` permite comparar el costo de inferencia. En modo predeterminado se usa presupuesto cero. Con `--labels` puedes pasar una lista JSON de intervalos esperados con `start` y `end` para contar cortes omitidos y falsos positivos mediante cruce uno a uno con IoU de al menos 0,5. Sin etiquetas no se estima precisión. La naturalidad y la conservación semántica se evalúan viendo las uniones y usando la rúbrica humana.

En una prueba de 112 s con dos bloques de transcripción y una espera estática, los tres perfiles conservaron aproximadamente 21 s y eliminaron una espera de 91 s. La primera corrida tomó 2,00–2,41 s y la corrida de reutilización 0,64–0,66 s en este entorno. Esta comparación mide un caso sintético en CPU con inferencia desactivada. No estima el rendimiento en videos largos ni la calidad de los modelos.

## Qué verificar en una grabación real

- Comprueba que se vea el resultado de cada demo, aunque aparezca en un momento sin narración.
- Reproduce los empalmes antes y después de cada unión. Escucha cualquier sílaba perdida, corte de respiración o salto de volumen.
- Abre los SRT en la fuente depurada y comprueba dos muestras a cada lado de un corte largo.
- Si el navegador no reproduce el original MKV, ábrelo en tu reproductor local en el instante del informe HTML. El MP4 depurado puede revisarse en el mismo informe.
- Para pruebas remotas, usa un video autorizado en YouTube y uno en TikTok. Verifica primero la adquisición con conexión y luego repite la producción de clips sin conexión a partir de la sesión local.

La validación automática comprueba estructura audiovisual, duración y extremos de audio y video. La calidad semántica no queda certificada por la validación. Las esperas con movimiento se preservan. Se requiere inspección humana para un corte arriesgado, una respuesta incompleta o una frase abandonada que no tenga un reinicio exacto confirmado. El render de versiones recodifica video en tramos con cortes y usa espacio temporal. En esta entrega no hubo medición sobre GPU, directos de varias horas ni pruebas reales de acceso a las plataformas.

## Regresión B10.1 en la sesión de YouTube

La validación de B10.1 pasó 185 pruebas unitarias y 12 de integración. Una prueba con faster-whisper 1.2.1, modelo tiny real en CPU, procesó offline un video sintético de 469 s con audio Opus y voz sintetizada después de 458,73 s. Eliminó 454,946 s y validó un MP4 de 14,053 s. Las muestras de voz equivalentes difirieron como máximo 0,1 dB y el desfase medido al final fue de 3 ms. Esta prueba y la regresión que inyecta deliberadamente texto en el silencio comprueban escenarios distintos. La sesión de YouTube y su v001 requieren validación en el equipo que conserva ambos archivos.

Las mediciones aportadas ubican el silencio en el original y en v001 desde 0,001 s hasta 458,730479 s. Ambos tienen audio audible después de ese intervalo. B10.1 elimina el veto de transcripciones contradichas por silencio, vuelve a evaluar el contenido visual y produce una nueva versión. La duración de una edición depende de la evidencia observada y de los márgenes del perfil. El objetivo no es alcanzar una duración fija.

Activa el entorno habitual y ejecuta desde un checkout con B10.1. Si tu checkout contiene cambios locales, usa un segundo worktree y deja la sesión en su ruta actual.

```bash
sesion=/home/bodegafresh/git/ai-local-clipping-b10/sesiones/prueba-youtube-01
original="$sesion/source/IHmSRJTRTi0.mp4"

python -m clipper "$original" --source-edit only \
  --source-edit-session "$sesion" --source-edit-profile conservative \
  --source-edit-validation full --force-stage transcript --resume

python -m clipper "$sesion" --source-edit review
```

El comando usa el original verificado por la sesión, sin adquirir el video otra vez. Mantiene v001 y crea la siguiente versión disponible. Revisa `analysis/asr_validation.json`, `edit_plan.json` y `validation.json` antes de producir clips.

Para aislar los síntomas de reproducción, prueba ambos archivos y el nuevo resultado con decodificación por software:

```bash
ffmpeg -nostdin -v error -xerror -hwaccel none -i "$original" \
  -map 0:v:0 -map '0:a?' -f null -

ffmpeg -nostdin -v error -xerror -hwaccel none -i "$sesion/versions/v001/edited.mp4" \
  -map 0:v:0 -map '0:a?' -f null -
```

Para el nuevo resultado usa la ruta que imprime la aplicación. Un error que solo aparece en VLC con VA-API merece una prueba separada del reproductor y del driver. Los mensajes de VLC por sí solos no prueban corrupción. La validación de B10.1 conserva PTS/DTS legítimos y compara DTS por pista sin exigir orden de presentación de los B-frames.

### Si el silencio inicial quedó en REVIEW

Si ya viste el inicio y los cambios de pantalla de ese tramo se pueden descartar, puedes autorizar solo el recorte del silencio de apertura. La opción conserva los márgenes del perfil, exige confirmación acústica, protege la voz validada y deja intacta la regla visual de los silencios intermedios y del final. Un archivo completamente silencioso no obtiene esta excepción.

```bash
python -m clipper "$original" --source-edit only \
  --source-edit-session "$sesion" --source-edit-profile conservative \
  --source-edit-trim-silent-intro --source-edit-validation full --resume

python -m clipper "$sesion" --source-edit review
```

La decisión aparece con la evidencia `explicit_intro_permission`. Si se acepta exactamente el candidato de 2,00–456,73 s de la sesión de regresión, la duración prevista ronda los 821,02 s. Verifica el intervalo, la duración y la primera frase en el nuevo informe.
