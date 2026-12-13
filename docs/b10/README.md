# B10 · Edición local del video largo

Graba, depura y revisa antes de decidir qué video usar para los clips. Puedes guardar el MP4 depurado indefinidamente. La URL de adquisición y las referencias de publicación son opcionales y se guardan con su propia procedencia.

## Grabar y preparar

En OBS elige una carpeta de grabaciones y guarda la toma como MKV o MP4, manteniendo la orientación original. Para una demo de correos usa datos de prueba y captura la ventana de la demo. La edición elimina intervalos audiovisuales. Los datos personales que queden visibles, narrados o escritos en artefactos requieren protección aparte.

Usa el entorno virtual habitual de AI Local Clipping en Fedora, con `ffmpeg`, `ffprobe` y las dependencias Python del proyecto disponibles. Desde el checkout ejecuta `python -m pip install -e .` o invoca `python -m clipper` en ese entorno. `yt-dlp` se usa únicamente al adquirir una URL. Las opciones de B10 están en `clips --help`.

## Primer flujo supervisado

Usa la misma sesión en todas las etapas. Conviene mantener los clips del original y los del depurado en carpetas distintas para poder compararlos.

```bash
video="./grabacion.mkv"
sesion="./sesiones/demo-correo"

clips "$video" --source-edit only --source-edit-session "$sesion" \
  --source-edit-profile conservative --resume
clips "$sesion" --source-edit review
```

Abre la ruta `edit_report.html` que muestra el CLI. El informe permite revisar el original, el MP4 depurado, la justificación y el contexto de cada corte. Busca las transiciones en las que la demo cambia de pantalla o aparece un resultado y escucha la primera y última sílaba de cada unión. Puedes cerrar el proceso y quedarte con el archivo de video de la versión. Para un resultado sin cortes se conserva el contenedor original. Los subtítulos de revisión quedan en `review/transcript.srt` dentro de la versión.

| Decisión | Comando |
| --- | --- |
| Ver planes sin renderizar | `clips "$video" --source-edit plan --source-edit-session "$sesion" --source-edit-plan-out ./plan.json --resume` |
| Probar un perfil nuevo | `clips "$video" --source-edit only --source-edit-session "$sesion" --source-edit-profile balanced --resume` |
| Comparar todas las versiones | `clips "$sesion" --source-edit review --source-edit-action compare` |
| Aprobar una versión | `clips "$sesion" --source-edit review --source-edit-version v001 --source-edit-action approve` |
| Rechazar una versión | `clips "$sesion" --source-edit review --source-edit-version v001 --source-edit-action reject` |

Para ajustar una decisión, copia `edit_plan.json` fuera de la versión. Cambia a `KEEP` el intervalo que quieres restaurar. Guarda el JSON y ejecuta `clips "$video" --source-edit only --source-edit-session "$sesion" --source-edit-plan-in ./plan-corregido.json --resume`. El motor vuelve a comprobar el plan y guarda una nueva versión cuando el resultado difiere. `--source-edit-evaluation evaluacion.json` admite calificaciones de 1 a 5 por criterio y observaciones locales al aprobar o rechazar.

## Generar clips y dejar todo en tu equipo

```bash
clips "$sesion" --source-edit-session "$sesion" --clip-source original \
  --style educar --render-dir ./clips-original -o ./clips-original/clips.json --resume

clips "$sesion" --source-edit-session "$sesion" --clip-source edited \
  --source-edit-version v001 --style educar --render-dir ./clips-depurado \
  -o ./clips-depurado/clips.json --resume
```

La sesión aporta las transcripciones y evidencias, así que estos comandos reutilizan el trabajo anterior. Si eliges `v001` explícitamente, puedes utilizarla antes de evaluarla. Pasar el MP4 depurado como entrada directa también funciona con el CLI convencional, incluso si solo tienes ese archivo.

## Trabajar sin Internet

Agrega `--offline` a los comandos locales. Usa un servidor Ollama en loopback con sus modelos ya descargados. Para la primera transcripción, indica `--whisper-model /ruta/al/modelo.pt` para OpenAI Whisper o una carpeta local completa para faster-whisper. Puedes usar `--transcript ./transcripcion.json` si ya tienes la transcripción. Una sesión ya analizada permite producir clips sin indicar un modelo Whisper. `--source-edit-budget 0` desactiva las sugerencias del editor Ollama y conserva las reglas locales de edición.

Para probar un origen de YouTube o TikTok con autorización, usa su URL como entrada con `--source-edit only --source-edit-session "$sesion"` sin `--offline`. La descarga se conserva en la sesión. A partir de ese momento puedes pasar la carpeta de sesión para revisión y clipping desde el archivo local. Los errores de adquisición se informan como fallos.

## Automatizar después de probar

```bash
clips "$video" --source-edit on --source-edit-session "$sesion" \
  --source-edit-profile conservative --style educar --render-dir ./clips-auto \
  -o ./clips-auto/clips.json --resume
```

El modo `on` valida la edición y usa el depurado. Si omites `--render-dir`, escribe los clips en una carpeta `.media` junto al manifiesto. Termina con error si el video no supera la validación. Si autorizas `--source-edit-fallback original`, ante un fallo de edición continúa con el original y registra la fuente elegida. Un plan con cero cortes puede ser válido. El modo habitual `off` sigue siendo el predeterminado.

## Registrar una publicación más adelante

Publica por tu cuenta si lo decides. Registra una referencia elegida por ti y actualiza solo el copy de los clips ya exportados:

```bash
clips "$sesion" --source-edit review --source-edit-action register-publication \
  --source-edit-version v001 --source-url 'https://youtu.be/ID_PUBLICADO' \
  --source-edit-refresh ./clips-depurado/clips.json
```

Omite `--source-edit-version` al registrar una referencia que corresponda al original. Para declarar una URL directamente al generar clips, usa `--source-url` y `--source-url-domain original|edited` cuando la publicación tenga una línea temporal distinta a la fuente de clipping. YouTube admite enlaces temporales. Para otros dominios se usa la URL pública como referencia. La asociación es declarada por el usuario. B10 conserva los intervalos de ambas líneas temporales aunque los clips nunca se publiquen.

Consulta [arquitectura, EDL y recuperación](architecture.md) y [verificación y benchmark](verification.md).
