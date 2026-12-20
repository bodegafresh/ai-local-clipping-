# ai-local-clipping

CLI local que convierte videos largos (pódcast, entrevistas, streams) en clips listos para TikTok, Instagram Reels y YouTube Shorts.

Pipeline:

1. Descarga el video con `yt-dlp` si se pasa una URL (mejor video + mejor audio).
2. Extrae y limpia el audio a WAV mono 16 kHz con `ffmpeg`: alto-paso 90 Hz, anti-hiss, `afftdn`, realce de presencia vocal a 2.8 kHz, compresión con makeup y `dynaudnorm` frase por frase. Si están instalados, aplica DeepFilterNet antes de FFmpeg; con `--isolate-vocals` usa demucs. Nunca elimina silencios, así que los timestamps siguen alineados con el video.
3. Transcribe con **Whisper** (palabra por palabra cuando el backend lo permite; `faster-whisper` usa VAD con 750 ms de silencio mínimo y 250 ms de padding, más un prompt inicial con términos de programación, Linux y español de Chile).
4. Enriquece la transcripción con pausas dramáticas (`[PAUSA x.xs]`), énfasis (`[ÉNFASIS ALTO]`) y reacciones (`[REACCIÓN/RISAS]`) calculadas sobre el WAV limpio.
5. Localiza tramos y evidencia con **Ollama** usando el `--style` editorial (`auto`, `humor`, `noticias`, `vender`, `educar`, `debate`, `gaming`) y, si hay un modelo multimodal como `qwen3-vl:8b`, valida 4 keyframes por candidato con `--vision`. El perfil `gaming` (o `auto` detectado en video vertical con exclamaciones y picos de energía) busca Tensión → Clímax → Reacción y usa un rango de 20-42 s.
6. Después de fijar los tramos definitivos, el editor de Ollama redacta el copy desde el extracto de cada clip. `clips.json` conserva ranking, evidencia acústica y visual y copy de publicación; cada MP4 tiene sus metadatos en un JSON separado.
 7. Renderiza MP4 verticales 9:16: si `demucs` está disponible, aísla la voz del segmento y mezcla 100 % de voz con 12 % de ambiente; aplica siempre la cadena de alto impacto vocal (`volume=6dB`, realce 2.6/4.5 kHz, compresión 5:1, `dynaudnorm` rápido y `alimiter`) y codifica AAC 192k/48 kHz estéreo. También restaura video SD con `--enhance-video fast` (o `ai` vía Vulkan), encuadra al hablante cuando la detección de rostro es confiable y, si no, muestra el cuadro completo sobre un fondo difuminado. Con `--viral-fx on` (por defecto) añade un HookBanner editorial de 0.0 a 3.8 s (tarjeta oscura semitransparente, texto blanco y últimas dos palabras en menta), subtítulos karaoke agrupados en 4-6 palabras (máx. 34 caracteres, salto `\N` al superar 20, permanencia mínima de 1.25 s y cola de lectura de 0.45 s) con escalada suave de 96% a 100%, micro-zoom de 1.0x a 1.12x en énfasis/pausas (excepto en fuentes verticales nativas), barra de progreso superior en `y=0` y SFX opcionales desde `assets/sfx`; guarda además un SRT relativo al clip.
 8. Detecta diagramas, diapositivas o código con el modelo multimodal (o OpenCV como respaldo) y aplica `--diagram-zoom auto` una vista general completa de 0 a 2.5 s, un recorrido horizontal 1.75x hasta 3.5 s antes del final y un cierre panorámico sin recortar bordes; si además se detecta una webcam en esquina, `--split-webcam auto` la muestra a 440x260 en `y=150` con borde menta sobre el diagrama centrado. El audio se mide en 1 s: con piso < -45 dB usa una cadena de estudio transparente (`loudnorm`) y sin demucs; con más ruido activa el realce vocal. El audio limpio se calcula una sola vez y se reutiliza en cada render con `-ss`/`-t`.
 El render usa `h264_vaapi` cuando hay `/dev/dri/renderD128`, con fallback a `libx264 -preset veryfast`, y procesa hasta 2 clips en paralelo.

## Requisitos

```bash
sudo apt install ffmpeg
curl -fsSL https://ollama.com/install.sh | sh
ollama pull qwen2.5:7b
ollama pull qwen3-vl:8b
ollama serve
```

## Instalación del CLI

```bash
python3 -m pip install -e .
```

Esto instala el comando `clips` y `openai-whisper`. Opcionalmente puedes usar `faster-whisper` (`python3 -m pip install -e '.[faster]'`), aislamiento de voz (`python3 -m pip install -e '.[voice]'`) o `realesrgan-ncnn-vulkan` para `--enhance-video ai`; el CLI detecta automáticamente lo que esté disponible y usa FFmpeg como respaldo. Para la capa visual, `qwen3-vl:8b` se detecta solo; todas las peticiones a Ollama mantienen el modelo cargado 5 minutos (`keep_alive: "5m"`) para evitar recargas entre etapas.

## Uso

```bash
clips "https://www.youtube.com/watch?v=yAMoc5c05V4"
```

Si el video fue grabado con OBS, puedes conservar la referencia al original:

```bash
clips grabacion.mp4 --source-url "https://youtu.be/yAMoc5c05V4" --render-dir clips
```

O con un archivo local:

```bash
clips raw.mp4 -o clips.json --clips 6 --min-duration 20 --max-duration 55
```

Renderizar además los MP4 y los SRT:

```bash
clips raw.mp4 --render-dir clips --clips 5
```

Sin instalar el paquete:

```bash
python3 -m clipper raw.mp4 -o clips.json
```

Reutilizar una transcripción (evita volver a correr Whisper):

```bash
clips raw.mp4 --transcript transcripcion.json --transcript-out transcripcion.json
```

Para videos largos, el CLI divide la transcripción en bloques de hasta `--chunk-chars` caracteres, propone candidatos por bloque y los ordena localmente.

## Opciones principales

| Opción | Descripción | Default |
| --- | --- | --- |
| `--source-url` | URL original para enlazar cada clip con su minuto exacto | detectada de la entrada |
| `--clips` | Número máximo de clips | `5` |
| `--min-duration` / `--max-duration` | Rango de duración en segundos (con `--style gaming`: `20` / `42`) | `15` / `60` |
| `--whisper-model` | Modelo de Whisper | `medium` |
| `--whisper-prompt` | Contexto inicial para términos técnicos y español de Chile | prompt técnico incluido |
| `--whisper-language` | Idioma o `auto` | `es` |
| `--whisper-backend` | `auto`, `openai`, `faster` o `cli` | `auto` |
| `--ollama-model` | Modelo de Ollama | `qwen2.5:7b` |
| `--ollama-host` | URL del servidor | `http://127.0.0.1:11434` |
| `--style` | `auto`, `humor`, `noticias`, `vender`, `educar`, `debate` o `gaming` | `auto` |
| `--vision` / `--no-vision` | Forzar / desactivar verificación visual multimodal | automática |
| `--vision-model` | Modelo multimodal de Ollama | detección automática |
| `--diagram-zoom` | `auto`, `on` u `off` (Pan & Scan guiado sobre diagramas/diapositivas/código) | `auto` |
| `--split-webcam` | `auto`, `on` u `off` (webcam del presentador en recuadro superior) | `auto` |
| `--render-dir` | Carpeta para MP4 + SRT + TXT de publicación + JSON de metadatos | desactivado |
| `--framing` | `auto`, `face`, `fit` o `center` (encuadre del hablante) | `auto` |
| `--no-subtitles` | No quemar los subtítulos en el MP4 | desactivado |
| `--no-polish-subtitles` | No corregir los subtítulos de cada clip con Ollama antes de renderizar | desactivado (corrección activa) |
| `--no-clean-audio` | No limpiar el audio antes de transcribir | desactivado (limpieza activa) |
| `--no-vocal-boost` | No aplicar la cadena de alto impacto vocal en el MP4 final | desactivado (realce activo) |
| `--isolate-vocals` / `--no-isolate-vocals` | Forzar / desactivar aislamiento con demucs en la preparación del audio | automático si demucs está disponible |
| `--audio-mode` | `auto`, `studio` o `noisy` (según piso de ruido medido) | `auto` |
| `--enhance-video` | `auto`, `off`, `fast` o `ai` (la restauración IA solo se aplica si la fuente mide < 720p) | `auto` |
| `--viral-fx` | `on` u `off` (hook, karaoke, micro-zoom, barra y SFX) | `on` |
| `--verbose` | Imprimir el comando FFmpeg final | desactivado |
| `--no-vertical` | Conservar la relación de aspecto original | desactivado |

Los SFX virales se leen de `assets/sfx/` (o de la carpeta indicada internamente). Se usan `whoosh.wav` al inicio, `pop.wav`/`ding.wav` en los picos de énfasis, `ding.wav` de respaldo y `bass_drop.wav` en pausas de estilos `humor`/`debate`; se mezclan a -14 dB sobre la voz realzada. Si falta algún archivo, el render continúa solo con los efectos disponibles.

Con `--diagram-zoom auto`, el modelo multimodal (o la detección OpenCV de respaldo) marca la región del diagrama: la diapositiva se ajusta al ancho (`force_original_aspect_ratio=decrease` + `pad`) para no perder bordes, se muestra completa de 0 a 2.5 s, se recorre de izquierda a derecha a 1.75x hasta 3.5 s antes del final y vuelve a la vista completa para cerrar. Con `--split-webcam auto`, si se detecta una webcam en alguna esquina, el video principal se escala a 1080x960 en el centro, la webcam se recorta y se muestra a 440x260 en `y=150` con borde menta. `on` fuerza la opción (usando una región central por defecto y la esquina inferior derecha si no hay detección) y `off` la desactiva.

Si la fuente ya es vertical (`height >= width`), se detecta como nativa y se escala directamente a 1080x1920: no se aplican fondo difuminado, recorte facial, Pan & Scan de diagramas ni split-webcam, para no deformar ni perder acción de gameplay. En ese modo se usa audio `studio` transparente sin demucs, se conserva el sonido ambiente del juego y el perfil `auto` puede seleccionar `gaming`.

El perfil de audio se decide con `volumedetect` sobre el primer segundo: `studio` aplica `highpass=f=75,loudnorm=I=-15:TP=-1.5:LRA=11,alimiter=limit=0.95` y omite demucs, `afftdn`, ecualización agresiva y `dynaudnorm`; `noisy` conserva el realce vocal. El audio limpio se calcula una sola vez y se reutiliza en los tres renders mediante `-ss`/`-t`, en vez de repetir demucs por clip. `faster-whisper` usa `beam_size=1`, VAD con 750 ms y `speech_pad_ms=250`, e `initial_prompt` con desarrollo de software, Linux, Fedora, Python, C++, FFmpeg, UDP, WebSockets, GitHub, APIs, Whisper y Ollama. Antes de escribir los SRT/ASS de cada clip, Ollama corrige únicamente las líneas de ese clip con el modelo textual y `temperature=0.1` por defecto, sin cambiar la cantidad de bloques ni sus tiempos; si falla o cambia el conteo, conserva el texto original de Whisper. Los keyframes se extraen en una sola llamada FFmpeg a 384 px y las peticiones de visión mantienen el modelo cargado 5 minutos.

Cada `clip_XX.txt` separa la descripción de TikTok / Instagram Reels / YouTube Shorts (sin URL externa, con atribución y hashtags), el primer comentario para Facebook Reels / X / LinkedIn (URL con `t=Ns` si existe fuente) y la instrucción de Video relacionado en YouTube Studio. `clip_XX.json` y `clips.json` comparten `publicacion.descripcion_sin_link` y `publicacion.primer_comentario_link` (null sin URL). Separar enlaces es una estrategia editorial, no una garantía de alcance.

`--min-clip-words N` establece el mínimo de palabras útiles (entero positivo). Sin argumento: 22, o 8 para gaming con evidencia acústica. Se excluyen muletillas y etiquetas, y se rechazan pruebas de audio en los primeros 45 segundos. Si todos fallan, se conserva el mejor con advertencia `FALLBACK_CALIDAD`; revisar antes de publicar. El filtro se aplica después del refinamiento visual y también a la selección heurística. El copy se limpia de patrones conocidos de tercera persona, CTA genéricos y ruido fonético; no sustituye una revisión semántica humana.


El CLI imprime al final los tiempos por etapa (`duracion`, `perfil`, `audio_prep`, `whisper`, `audio_enrich`, `ollama_model_check`, `ollama_texto`, `vision_llm`, `subtitle_polish`, `render_total`, `json_output`, `total`) y `clips.json` incluye `tiempos_segundos` y `tiempos_render_por_clip` con `face`, `layout_cv`, `subtitulos`, `ffmpeg_render` y `metadata` por clip.

## Presupuestos de inferencia de Ollama

Cada petición tiene un límite de 180 s, incluida la consulta de capacidades si hace falta. El límite se aplica a la conexión, los encabezados y el cuerpo, incluso cuando el servidor sigue enviando datos. La salida tiene un `num_predict` explícito y un máximo configurable de 4.096 tokens por petición.

| Rol | Contexto solicitado | Tokens de salida | Temperatura |
| --- | ---: | ---: | ---: |
| Selección | 16.384 | 2.048 | 0,2 |
| Editorial | 16.384 | 768 | 0,2 |
| Visión | 8.192 | 768 | 0,1 |
| Subtítulos | 16.384 | 1.024 | 0,1 |

La penalización por repetición inicial es 1,1. Si el modelo anuncia un contexto máximo menor, se usa ese máximo. La estimación de entrada reserva espacio para plantilla, JSON Schema, salida y fotogramas. `--chunk-chars` sigue controlando el tamaño inicial de los bloques de selección.

Las opciones `--ollama-timeout`, `--ollama-num-ctx`, `--ollama-num-predict`, `--ollama-temperature`, `--ollama-repeat-penalty` y `--ollama-thinking` tienen prioridad sobre variables por rol, variables generales y valores iniciales, en ese orden. Para variables generales usar `CLIPS_OLLAMA_<OPCIÓN>` y para un rol `CLIPS_OLLAMA_<ROL>_<OPCIÓN>`. Las opciones se escriben como `TIMEOUT`, `NUM_CTX`, `NUM_PREDICT`, `TEMPERATURE`, `REPEAT_PENALTY` y `THINKING`. Roles de inferencia del CLI: `SELECTOR`, `EDITORIAL`, `VISION` y `SUBTITLES`. Se conservan `OLLAMA_HOST`, `OLLAMA_MODEL` y `--vision-model`. `CLIPS_OLLAMA_SUBTITLES_MODEL` permite elegir un corrector distinto del modelo textual.

```bash
CLIPS_OLLAMA_SELECTOR_NUM_PREDICT=2048 CLIPS_OLLAMA_VISION_TIMEOUT=75 \
  clips raw.mp4 --transcript transcripcion.json --style educar --clips 4
```

`THINKING=auto` solicita `think: false` si el modelo admite el control booleano. `require-off` exige confirmarlo y `model-default` deja que el modelo decida. La verificación multimodal requiere que `/api/show` anuncie capacidad de visión. `--no-vision` mantiene disponibles el encuadre y la composición local.

Una respuesta válida requiere `done: true`, `done_reason: "stop"` y JSON conforme al contrato local. Las respuestas truncadas, incompletas o fuera de presupuesto producen un error explícito. Si el servidor rechaza específicamente el formato JSON Schema, se vuelve a intentar una vez en modo JSON con el mismo plazo y validación local. La consola presenta por petición el rol, el modelo, el tiempo, los tokens y la velocidad cuando Ollama incluye esas métricas.

## Recuperación de selección

La selección tiene un presupuesto de 360 s (`--selection-budget`), incluidas las sondas del modelo, los intentos y las pausas de reintento. El saldo se reparte entre los bloques pendientes. `--selection-requests-per-block` limita el número de peticiones HTTP por bloque original, incluidas sus subdivisiones y el cambio de formato. El valor inicial es 3. `--vision-budget` y `--subtitles-budget` controlan etapas independientes con valores de 120 s y 90 s.

Un timeout, un HTTP transitorio o una respuesta inválida puede activar un reintento con pausa acotada. Si hay margen, una respuesta truncada o una entrada fuera de contexto puede dividir el bloque en tramos más cortos. Se conservan las marcas absolutas de la fuente y los candidatos de bloques ya completados. El ranking ordena y deduplica localmente. Si una revisión visual deja un tramo sin contenido útil o crea un duplicado, el pipeline intenta recuperar un candidato válido. Cuando faltan clips, la selección heurística puede completar los que superen el filtro de calidad.

`advertencias` en `clips.json` identifica las causas, los bloques afectados y cualquier `RESULTADO_DEGRADADO`. Una configuración permanente inválida o la ausencia de clips utilizables termina con código 1. Cancelar con Ctrl+C termina con código 130. Los checkpoints conservan el trabajo compatible para retomarlo en otra ejecución.

Si la respuesta visual excede el contexto o se trunca, el CLI reintenta con menos fotogramas. Si el formato reducido también falla por tamaño, los clips restantes pasan al encuadre local. En instalaciones de OpenCV sin el clasificador Haar, el modo automático puede usar encuadre completo y mantener la detección local de diagramas.

## Reanudar una ejecución

La caché local guarda la transcripción y el análisis acústico compatibles aunque no se indique `--resume`. Con `--resume` se reutilizan además los bloques de selección, el ranking, la visión, el copy, los subtítulos corregidos y los renders publicados y verificados. Repite el comando con el mismo `--render-dir` para reutilizar MP4 existentes. El contenido descargado se valida por su huella tras cada adquisición.

La caché usa `$XDG_CACHE_HOME/ai-local-clipping` o `~/.cache/ai-local-clipping`. `--cache-dir` cambia la ubicación y `--no-cache` desactiva lecturas y escrituras de checkpoints. `--force-stage` es repetible y acepta `transcript`, `enrichment`, `selection`, `ranking`, `vision`, `editorial`, `subtitles`, `render` y `export`. Los manifiestos privados de cada ejecución quedan bajo `runs/`. La compatibilidad del modelo de Ollama se comprueba con el digest informado por el servidor.

## Copy editorial por clip

El editor redacta título, hook de hasta cinco palabras, descripción, CTA y 4–5 hashtags. Puede usar el modelo textual de selección o un modelo independiente mediante `--editorial-model` o `CLIPS_OLLAMA_EDITORIAL_MODEL`. Su presupuesto por ejecución es de 75 s y se ajusta con `--editorial-budget`. El resultado se contrasta con el extracto del tramo final. Un modelo caído, una cita sin respaldo o una cifra ausente del extracto activa el copy determinista y deja constancia en las advertencias. `--no-editorial` elige directamente el copy local. `--no-vision` omite Ollama multimodal y conserva el encuadre local.

Ejemplo para retomar una corrida con el mismo video y la misma salida:

```bash
python3 -m clipper video.mp4 --resume --style educar --render-dir ./renders -o ./clips.json
```

Para cambiar solo la redacción, repite el comando con `--force-stage editorial`. El MP4 puede reutilizarse si los campos quemados en el video siguen iguales. Los checkpoints se conservan en disco hasta que se retiren localmente.

## Informe de ejecución

Cada corrida escribe `<nombre de salida>.run.json` al cerrar, también ante error o Ctrl+C si el destino sigue disponible. El informe incluye tiempos de etapa, etapas interrumpidas, checkpoints, reintentos, motivos de rechazo, fallbacks y tiempos de render por clip. Las llamadas de Ollama indican rol, bloque o clip, intento, tipo de respuesta, presupuesto y tiempos de carga, entrada y generación. Los conteos y velocidades ausentes se representan con `null`. Los tiempos de un render reutilizado se identifican como históricos.

El informe registra el endpoint como ruta de API. Los prompts, las respuestas de texto, las imágenes y las URLs con credenciales permanecen fuera del informe. La configuración efectiva aparece como campos permitidos y las transferencias solo como conteos de bytes. El informe se genera también con `--no-cache`.

## Comparar modelos localmente

El benchmark llama a los especialistas de producción con el mismo material, separa corridas frías y calientes y guarda informes JSON y CSV. Incluye una matriz textual, una visual y un modo opcional de render completo. [Comandos para Fedora, métricas y rúbrica](benchmarks/README.md).

## Control de recursos y validación local

Usa `--ollama-keep-alive 30s` para fijar la retención en todas las peticiones o configura valores por rol, como `CLIPS_OLLAMA_VISION_KEEP_ALIVE=0`. El valor inicial es cinco minutos. El valor cero pide liberar al terminar esa petición en Ollama. Evalúa ese ajuste en un servidor dedicado a la prueba. Se conservan los contextos y modelos configurados por rol.

`--chunk-overlap-seconds` controla cuánto contexto anterior recibe cada bloque, dentro del límite de caracteres. `--render-workers 1` limita el render a un clip simultáneo. El valor inicial es dos y Real-ESRGAN usa uno. `--resource-report` incluye muestras puntuales de memoria y modelos residentes entre etapas. El informe también registra el encoder seleccionado y el encoder efectivo por clip.

Consulta los [perfiles de comparación para Fedora](benchmarks/README.md#comparar-recursos-en-fedora) y las [pruebas integrales con reanudación](tests/integration/README.md).

## Formato de `clips.json`

```json
{
  "fuente": {"entrada": "raw.mp4", "duracion_segundos": 771.25, "idioma": "es"},
  "resumen": {
    "general": "Resumen del contenido...",
    "temas": ["tema 1", "tema 2"],
    "tono": "divulgativo",
    "audiencia": "creadores de contenido"
  },
  "clips": [
    {
      "id": "clip_01",
      "inicio": 42.5,
      "fin": 78.2,
      "duracion_segundos": 35.7,
      "inicio_tiempo": "00:00:42.500",
      "fin_tiempo": "00:01:18.200",
      "titulo": "Gancho del clip",
      "descripcion": "Texto listo para publicar",
      "tags": ["tag1", "tag2"],
      "hashtags": "#tag1 #tag2",
      "transcripcion": "Lo que se dice en el fragmento",
      "formato": {
        "relacion_aspecto": "9:16",
        "resolucion": "1080x1920",
        "encuadre": "rostro",
        "recorte": [320, 0, 405, 720],
        "subtitulos_incrustados": true
      },
      "publicacion": {
        "tiktok": {"titulo": "...", "descripcion": "..."},
        "instagram_reels": {"titulo": "...", "descripcion": "..."},
        "youtube_shorts": {"titulo": "...", "descripcion": "...", "tags": "..."}
      },
      "archivo": "clips/clip_01.mp4",
      "subtitulos": "clips/clip_01.srt"
    }
  ]
}
```

## B09 · Analítica social local

`clips-social` importa ejecuciones, asocia publicaciones a versiones de clips y conserva métricas observadas en SQLite. Incluye comparaciones por antigüedad, experimentos, dashboard local y un flujo de feedback con aprobación humana. TikTok y Ollama son integraciones opcionales.

```bash
clips-social init
clips-social import --clips ./clips.json
clips-social metrics import --file docs/b09/metrics.example.csv
clips-social report --window 24h
clips-social dashboard
```

Consulta la [guía operativa B09](docs/b09/README.md) para OAuth, Fedora, plantillas, restricciones de las métricas y perfiles de feedback.

## B10 · Edición local del video largo

Edición opcional de grabaciones para conservar un video depurado y, cuando lo decidas, generar clips desde el original o desde una versión concreta. Puedes completar todo el flujo con archivos locales y sin publicación.

```bash
clips grabacion.mkv --source-edit only --source-edit-session ./sesiones/demo --resume
clips ./sesiones/demo --source-edit review
clips ./sesiones/demo --source-edit-session ./sesiones/demo --clip-source edited \
  --source-edit-version v001 --style educar --render-dir ./clips-depurado \
  -o ./clips-depurado/clips.json --resume
```

Consulta la [guía B10](docs/b10/README.md) para revisar el resultado, volver al original, editar un plan, trabajar sin Internet y activar la edición automática.

## B11–B15 · Clips y seguimiento de series en TikTok

Para una grabación de programación, ejecuta desde la raíz:

```bash
mkdir -p clips/python
clips grabacion.mp4 --style educar --tiktok --clips 4 \
  --min-duration 25 --max-duration 45 --series "Python local" --episode 1 \
  --hook-variant pregunta --code-layout --cover \
  --render-dir clips/python -o clips/python/clips.json
```

- **Selección.** `--tiktok` solicita hasta el doble de candidatos y puede aumentar el tiempo de procesamiento.
  Tras la validación visual, combina en partes iguales la puntuación original y siete señales editoriales
  en español. Conserva los mejores en orden cronológico. Consulta `crecimiento.desglose`, `prioridad`,
  `apertura_transcrita`, `cierre_transcrito` y `revisar` en cada clip. Las marcas de tres segundos son
  aproximadas si la transcripción solo tiene tiempos por segmento. La puntuación no predice seguidores.
- **Narrativa.** Elige `--hook-variant original` (predeterminado), `pregunta` o `extracto`.
  Las dos alternativas activan el modo TikTok y cambian el título visual sin modificar la voz.
  El banner muestra hasta cinco palabras. Revisa la pregunta y los nombres técnicos antes de publicar.
- **Serie.** `--series` también activa el modo TikTok. Numera desde `--episode` y agrega una invitación a
  seguir la serie en la descripción. Para continuar en otro lote indica el siguiente número disponible.
- **Imagen.** `--code-layout` usa encuadre `fit` cuando está en automático, desactiva el zoom automático
  de diagramas, el microzoom y los sonidos. Personaliza el acento de los subtítulos con `--accent FE2090`.
  También puedes usar `--no-hook`, `--no-microzoom` y `--no-sfx` por separado con `--viral-fx on`.
  `--cover` requiere renderizado y genera una portada JPG a los 0,5 s y un JPG de revisión
  (`clip_01.preview.jpg`). El marco amarillo orienta la revisión en móvil y queda fuera del MP4.
- **Medición.** Importa `clips/python/clips.json` con `clips-social import --clips` y vincula cada
  publicación según la [guía B09](docs/b09/README.md). En el [CSV manual](docs/b09/metrics.example.csv)
  completa `attributed_followers` solo si la fuente atribuye seguidores al video. La API integrada no
  devuelve ese dato. El informe calcula `followers_per_1000_views` para cada observación con vistas
  positivas y atribución conocida. El panel muestra mediana y cobertura por cohorte. Agrupa por serie,
  gancho o CTA y compara la misma ventana y procedencia.

Consulta el [plan de grabación y experimento de cuatro semanas](docs/plan-tiktok.md).

## Pruebas

```bash
python3 -m unittest discover -s tests -v
```

## B16–B20 · Producción desde varias grabaciones

`clips compose` analiza grabaciones numeradas y tomas alternativas, monta un maestro versionado y conserva las referencias al material original para los clips posteriores. Consulta la [guía de producción local](docs/b16-b20/README.md) para preparar grabaciones, usar Ollama, revisar uniones y validar el diagnóstico.
