# Producción local desde varias grabaciones

`clips compose` organiza tomas, reutiliza B10.2 para depurarlas y monta un maestro horizontal. Después de revisar el maestro puedes generar clips con el selector, la edición de copy, las funciones de TikTok y el render vertical del CLI habitual. El maestro y los clips son entregables distintos. La composición funciona con archivos locales y no requiere una cuenta ni una publicación.

El punto de partida es `d180ddf1ff2f96c39734549ec905b2a0e7856c65`, que contiene el PR #14 de B10.2. La vía de composición genera planes B10.2 sin render intermedio y preserva el umbral original de 90 s al usar `--source-edit` por separado.

## Preparar Fedora y las grabaciones

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
ffmpeg -version
ffprobe -version
clips compose --help
ollama list
```

Usa FFmpeg con los decodificadores de tus grabaciones y `libx264`. Ollama es opcional y se conecta solo en loopback. Para `--offline`, usa un modelo Whisper descargado o indica una transcripción local en el manifiesto. Si usas faster-whisper instala `.[faster]` y conserva `tokenizer.json` con el modelo. `--acceleration auto` prueba VA-API para codificar y registra si debe reiniciar la codificación en CPU. VA-API es independiente de ROCm y del backend Whisper.

Una carpeta puede contener `raw_1.mkv`, `raw_002_take_01.mp4`, `raw_002_take_02.mkv` y `raw_10.mov`. El orden es 1, 2, 10 y el grupo 2 tiene dos alternativas, que se conservan para revisión. `raw_2.mkv` equivale a la toma 0. Se rechazan los duplicados, incluso si cambian ceros a la izquierda o extensiones. La carpeta ignora videos cuyo nombre no empieza por `raw_` y señala los `raw_` ambiguos. Con un manifiesto puedes indicar otros formatos que lea FFmpeg, nombres arbitrarios, orden explícito y el índice de audio desde cero. Coloca el proyecto fuera de la carpeta de originales o en un subdirectorio aparte.

## De la planificación al maestro

```bash
clips compose prepare --topic 'Alertas desde Gmail' \
  --objective 'Convertir un aviso en una alerta verificable' --audience 'Pymes' \
  --duration 720 --clips 5 --demo 'Mostrar el correo de prueba y la alerta recibida' \
  --output plan-grabacion.json

clips compose build --folder ./grabaciones --project ./produccion \
  --plan-only --offline --whisper-model /ruta/whisper-medium.pt --resume

clips compose build --project ./produccion --effects subtle --resume
clips compose compare --project ./produccion
clips compose review --project ./produccion --version v002
```

La planificación propone cinco bloques, tiempos, nombres y tomas alternativas. Guárdala junto a las grabaciones, ajusta `sources` a tus archivos y usa `--manifest plan-grabacion.json` para utilizarla como contexto. `--folder`, `--manifest` y una lista posicional son entradas mutuamente excluyentes. La sintaxis de lista es `clips compose build --project ./produccion raw_1.mkv raw_2.mp4`. El proyecto recuerda las últimas entradas y opciones para que puedas reanudarlo o renderizar después del plan.

Ejemplo de manifiesto con orden explícito y protección de una demostración silenciosa de 15 s:

```json
{
  "schema_version": 1,
  "title": "De un correo a una alerta",
  "topic": "Automatización cotidiana",
  "objective": "Verificar una alerta de prueba",
  "audience": "Pymes",
  "language": "es",
  "style": "educar",
  "sources": [
    {"path": "intro.mkv", "group": 1, "audio_track": 1},
    {"path": "demo-a.mp4", "group": 2, "take": 1, "protected": [[16, 31]]},
    {"path": "demo-b.mkv", "group": 2, "take": 2, "transcript": "demo-b.transcript.json"},
    {"path": "cierre.mov", "group": 3}
  ],
  "expected_chapters": [{"group": 2, "role": "demonstration"}],
  "output": {"width": 1920, "height": 1080, "fps": 30},
  "clip_count": 5,
  "clip_ranges": [[25, 45], [40, 65]],
  "models": {"source_editor": "qwen2.5:7b", "content_director": "qwen2.5:7b"},
  "effects_options": {"noise_reduction_db": 3, "sharpen": 0.15}
}
```

`--take 2:1` autoriza una elección manual. La selección automática puntúa claridad aproximada, señal acústica, cierre de frases, repeticiones y calidad de imagen como indicador de resolución. Elige una toma completa por grupo. Puede recortar dentro de ella con las guardas de B10.2 y mantiene el orden principal. El informe muestra alternativas y empates cercanos. Los grupos ausentes que estén declarados en `expected_chapters` necesitan otra grabación. El director también señala problemas potenciales respaldados por identificadores, pero su clasificación editorial requiere revisión.

El modo `conservative` usa 40 s para el silencio largo. `--silence` cambia ese umbral. `balanced` y `aggressive` activan las políticas de pausa de B10.2. Un corte sigue requiriendo evidencia compatible y no puede eliminar un intervalo protegido. `--budget 0` permite validar el montaje determinista. Con inferencia activa, el 75 % del presupuesto se reparte por cantidad y duración de las fuentes y el 25 % se dedica al director. Whisper, FFmpeg y las comprobaciones técnicas tienen tiempos propios. `edit_preferences` admite un objeto de preferencias de B10.2. `models.visual_director` permite usar la revisión visual opcional de B10.2.

## Revisar, corregir y crear clips

Abre `review.html` desde el disco para ver el maestro, las uniones, las tomas originales y las decisiones. Si quieres editar, descarga las correcciones propuestas. Cambia `takes` para elegir otra toma. Añade identificadores de fuente a `keep_whole_sources` para restaurar la toma completa o añade un mapa `keep_decisions` de fuente a lista de identificadores de decisiones para restaurar intervalos específicos. La corrección está ligada a la huella del plan base y a las fuentes de esa versión.

```bash
clips compose build --project ./produccion --corrections ./compose-review.json --resume
clips compose compare --project ./produccion
clips compose map --project ./produccion --version v003 55 75
clips compose review --project ./produccion --version v003 --action approve
clips compose clips --project ./produccion --version v003 -- \
  --clips 5 --min-duration 25 --max-duration 45 --series 'Gmail se automatiza' --episode 1
```

Usa los identificadores devueltos por tu proyecto. `--auto` autoriza el clipping posterior de la versión que se esté creando. Una versión rechazada o marcada `NEEDS_RECORDING` no se puede usar para clipping. El clipping reutiliza la transcripción del maestro, valida candidatos de la planificación y también descubre otros. Cada clip conserva todos los tramos originales cuando cruza una unión. `--feedback-profile` tras `--` acepta el perfil activo de B09 por la ruta habitual. Los clips pueden importarse en `clips-social` con los comandos existentes cuando quieras vincular métricas observadas.

Puedes registrar un JSON de evaluación con `--evaluation evaluacion.json` al aprobar o rechazar. Criterios admitidos: `information`, `narrative`, `voice`, `visual`, `cuts`, `pace`, `education`, `overall`, con valores enteros de 1 a 5. `clips compose feedback --project ./produccion --draft ./preferencias-borrador.json` resume respuestas. Solo sugiere un perfil ya evaluado si tiene tres o más versiones aprobadas con valoración global y media de al menos 4. El borrador requiere aplicación explícita mediante el manifiesto o CLI.

Para revisar una unión con una nueva transcripción local sin regenerar el maestro:

```bash
clips compose recheck --project ./produccion --version v003 --at 55 --radius 3 \
  --whisper-model /ruta/whisper-medium.pt --output union-55.json
```

## Contratos y almacenamiento

```mermaid
flowchart TD
  A[Inventario y tomas] --> B[Análisis B10.2]
  B --> C[Selección y dirección]
  C --> D[Plan y montaje]
  D --> E[Maestro y transcripción]
  E --> F[Revisión y clips]
```

| Artefacto | Función |
| --- | --- |
| `project.json` y `request.json` | Identidad y parámetros para reanudar |
| `analysis/` y `cache/` | Análisis y checkpoints por huella, configuración y modelos, con tramos codificados reutilizables si se usa `--resume` |
| `versions/vNNN/assembly.json` | Fuentes, huellas, elecciones, intervalos protegidos y cuadrícula de montaje |
| `timeline.json` | Tramos con referencia al original y posición efectiva en el maestro |
| `transcript.json`, `transcript_provenance.json`, `subtitles.srt` | Texto remapeado, índices originales y subtítulos. El enriquecimiento acústico se recalcula al generar clips |
| `effects.json` | Configuración permitida por tramo |
| `takes.json` y `direction.json` | Alternativas, evidencia, resultados parciales y referencias narrativas |
| `clip_opportunities.json` | Candidatos por rangos de duración y fragmentos originales |
| `validation.json` y `run.json` | Verificación técnica y estado de ejecución |

El render aplica ajuste de aspecto con relleno, CFR y una pista estéreo a 48 kHz. Usa la pista de voz seleccionada y conserva intactos los originales con todas sus pistas. El montaje usa cortes directos. La salida de video de cada tramo se comprime una vez y se concatena por stream copy en el maestro. El audio se une en PCM y se comprime una sola vez en AAC. Cada unión se representa en una rejilla de cuadros y muestras. Los extremos de video y audio se validan con FFprobe y decodificación completa por software. Se incluyen hasta 12 comparaciones puntuales de imagen y señal. Las versiones se publican atómicamente y las reanudaciones pueden enlazar medios inmutables ya verificados dentro del mismo proyecto. Mantén los archivos de `versions/` en modo de solo lectura operativo. Puedes mover `cache/render/` para recuperar espacio cuando el proyecto no esté en ejecución. El maestro publicado sigue disponible.

Los efectos `off`, `subtle`, `educational` y `dynamic` controlan suavizado de uniones y compresión acústica según el perfil. La reducción de ruido y la nitidez se autorizan con valores acotados en el manifiesto. No hay voz generada, música, overlays permanentes ni recortes visuales automáticos. La conversión HDR se rechaza explícitamente. Los controles iniciales no convierten todos los perfiles de color profesionales, ni garantizan comparaciones perceptuales de todos los cuadros. No se mezclan fragmentos de reintentos distintos ni se corrigen contradicciones eliminando voz automáticamente. La evidencia visual de oportunidades queda pendiente de evaluación por el selector y por el usuario.

## Validación local y diagnóstico

```bash
python -m unittest discover -s tests -v
python -m unittest discover -s tests/integration -v
clips compose diagnostics --project ./produccion --version v003 --output ./produccion-safe.zip
clips compose replay ./produccion-safe.zip
python -m benchmarks.compose --manifest ./plan-grabacion.json \
  --project ./produccion-benchmark --output ./benchmark.json --budget 0 \
  --whisper-model /ruta/whisper-medium.pt
```

Desde Fedora comprueba una unión con dos formatos, una demostración silenciosa y una toma reintentada. Inspecciona `validation.json` y compara parámetros, tomas y tiempos con `compare`. Activa Ollama en una segunda corrida y verifica cobertura y estados en `direction.json`. La clasificación de fuentes reutiliza B10.2. El director consolida etiquetas y extractos por bloques, con el capítulo anterior como contexto. Sus alertas pueden requerir regrabación. `PARTIAL` significa que falta cobertura semántica y `DEGRADED` que hay advertencias o fallback técnico. Una verificación técnica permite inspeccionar la versión antes de aprobarla editorialmente.

El ZIP `safe` elimina texto libre, transcripciones, medios y rutas. El replay verifica identidad de fuentes, orden, límites y coherencia temporal. Para exportar el diagnóstico de una corrida fallida, omite `--version` cuando el proyecto aún no haya publicado versiones. No reproduce FFmpeg, Whisper ni Ollama. Las pruebas del repositorio usan medios sintéticos y respuestas simuladas. El benchmark usa tus propias fuentes y reporta el tiempo de primera ejecución, el de reanudación y la coincidencia de la huella del maestro. Las pruebas con contenido personal, calidad editorial, GPU, HDR y modelos instalados quedan para el equipo local.
