# Benchmark local de AI Local Clipping

Ejecuta desde la raíz del repo con las dependencias del proyecto. Para la matriz visual y el pipeline completo instala también FFmpeg, FFprobe y OpenCV. Usa Ollama local con los modelos descargados. El benchmark consulta el estado de los modelos y realiza inferencia con las opciones de cada petición.

## Ejecutar en Fedora

```bash
destino="$HOME/Documentos/clips/benchmarks"

# Primera comprobación. Usa un modelo y dos especialistas.
python3 -m benchmarks.run_benchmark --output-dir "$destino" \
  --roles selector,editorial --models qwen2.5:7b --warm-runs 3

# Matriz textual completa.
python3 -m benchmarks.run_benchmark --output-dir "$destino" --roles selector,editorial

# Matriz visual y referencia OpenCV.
python3 -m benchmarks.run_benchmark --output-dir "$destino" --roles vision

# Corrida con la CLI, visión Ollama y render.
python3 -m benchmarks.run_benchmark --output-dir "$destino" \
  --roles pipeline --models qwen2.5:7b --pipeline-vision-model qwen3-vl:4b
```

| Rol | Entrada fija | Matriz inicial |
| --- | --- | --- |
| Selector | Transcripción y rangos de referencia | `qwen2.5:7b`, `qwen3:4b`, `qwen3:8b`, `qwen3:14b`, `gemma3:12b` |
| Editorial | Mismo extracto de la transcripción para todos los modelos | La matriz textual |
| Visual | Mismo video, intervalo de referencia, región de diagrama y posición de webcam | `qwen3-vl:4b`, `qwen3-vl:8b`, `minicpm-v:8b` y OpenCV |
| Pipeline | CLI con transcripción persistida, especialistas, subtítulos y render | Modelos textuales elegidos y un modelo visual opcional |

La configuración inicial usa semilla 42, contexto de 8.192 tokens, 90 s por petición, 180 s por etapa y bloques de 1.400 caracteres. El informe registra las opciones efectivas por petición. Para comparar corridas conserva los hashes del fixture, del video, de los modelos y de la configuración. El fixture sintético cubre 92 segundos e incluye dos ejemplos, segmentos de relleno y un diagrama. Usa material representativo para evaluar calidad editorial y visual en producción.

Para probar material privado, copia la estructura de [clipping-es-v1.json](fixtures/clipping-es-v1.json), reemplaza `transcript` y anota los rangos antes de ejecutar. El ROI usa `[x, y, ancho, alto]` normalizados al cuadro completo. Alinea los segundos con el comienzo del video. Usa `--fixture fixture-local.json --video video-local.mp4` para una evaluación visual propia. El video autogenerado solo representa el ejemplo incluido. El modo `pipeline` empieza desde la transcripción suministrada, desactiva los checkpoints y usa un directorio temporal distinto por ensayo.

## Lectura de resultados

Cada ejecución crea un directorio con `benchmark.json` y `benchmark.csv`. Estos informes contienen métricas y referencias por hash. Los prompts, la transcripción, el copy y las rutas locales quedan fuera.

- El primer ensayo se cuenta como frío cuando `/api/ps` confirma que el modelo está ausente. Si ya estaba cargado o el estado era desconocido, la fila fría queda marcada como no aplicable.
- El calentamiento se ejecuta y se excluye de las mediciones. Los ensayos se ejecutan en serie. Una repetición caliente con residencia ausente o desconocida se agrupa por separado como `warm_not_resident` o `warm_unverified`. La residencia corresponde al modelo principal de cada ensayo.
- La latencia es de pared. El JSON incluye tiempos de inferencia, conteos de tokens, velocidades por petición, estados de contrato, fallos y fallbacks. La tasa usa las peticiones de generación como denominador. Una petición truncada también cuenta como fallo. La validación del contrato y la calidad semántica son mediciones distintas.
- Los tiempos se resumen con recuento, rango, mediana y desviación absoluta mediana. El percentil 95 se incorpora con 20 observaciones o más.
- Los rangos se emparejan de uno en uno por IoU temporal de al menos 0,5. Para visión se informa IoU del ROI, coincidencia de la esquina y uso de OpenCV. La presencia de una cita editorial verifica su respaldo literal. Evalúa la fidelidad del copy completo con la rúbrica.
- `/api/ps` aporta una lectura de VRAM del modelo al comienzo y al cierre. El RSS se muestrea cada 100 ms para el proceso Python del benchmark en Linux y excluye Ollama y los subprocesos de CLI y FFmpeg. Estas lecturas pueden perder picos breves. Los campos ausentes se guardan como `null`. [Documentación de la sonda de Ollama](https://docs.ollama.com/api/ps).
- Un modelo ausente o incompatible aparece junto a su motivo. Las corridas degradadas y fallidas se conservan en el resumen.

## Rúbrica de evaluación humana

Añade `--review-pack` para guardar `blind-review.json` y una clave separada en `blind-review-key.json`. El primero contiene rangos, extractos y, según el rol, copy o regiones. Comparte el material únicamente con evaluadores autorizados y conserva la clave privada hasta cerrar la puntuación. Para visión, facilita el video común sin revelar el modelo. Guarda las notas de cada evaluador cuando haya desacuerdos.

Puntúa cada dimensión entre 1 y 5. Usa 1 para un resultado inutilizable o contrario a la evidencia, 2 si exige rehacer una parte sustancial, 3 si requiere una edición puntual, 4 si está listo con un ajuste cosmético y 5 si está listo y la evidencia respalda completamente el criterio. Marca como no aplicable una dimensión cuando falte evidencia para revisarla.

| Rol | Dimensiones y evidencia para una puntuación de 5 |
| --- | --- |
| Selector | **Relevancia** captura el aporte central. **Autonomía** conserva contexto y cierre. **Fidelidad** los límites y la cita corresponden a la fuente. **Utilidad** deja una acción o conclusión concreta. |
| Editorial | **Fidelidad** las afirmaciones se sostienen en el extracto. **Idioma** suena natural y consistente. **Hook** concreta el beneficio en cinco palabras o menos. **CTA** pide una acción específica ligada al clip. **Calidad editorial** el copy es publicable y aporta contexto útil. |
| Visual | **Encuadre** conserva el contenido relevante. **Diagrama** permanece legible. **Webcam** corresponde a la presencia y posición reales. **Composición** mantiene jerarquía y evita superposiciones. |
| Pipeline | Aplica las dimensiones anteriores al resultado final y revisa **subtítulos** y **audio** con el MP4. |

Guarda puntuaciones y notas de revisión por separado de las métricas deterministas. Si evalúas con otro modelo, identifica su digest, prompt y configuración y guarda sus juicios por separado de la revisión humana.

## Comparar recursos en Fedora

La primera medición sobre el fixture sintético usó `qwen2.5:7b`, Ollama 0.40.3 y contexto de 8.192. Ollama informó **4,56 GiB de VRAM del modelo residente**. El selector tardó **45,21 s** de mediana en caliente. El bloque que agotó 2.048 tokens tardó cerca de 35 s y se recuperó por subdivisión. Los intervalos de referencia no coincidieron en esos tres ensayos. El editor tardó **2,62 s** de mediana y cumplió los tres contratos. Estos resultados son una línea base de esa entrada. La calidad editorial y la memoria durante un render requieren mediciones adicionales.

Para comparar modelos, cambia solo `--models`. Para comparar contexto, cambia solo `--num-ctx`. Deja la semilla, los límites de salida, el tamaño de bloque y el solapamiento iguales durante ambas comparaciones.

```bash
destino="$HOME/Documentos/clips/benchmarks"

python3 -m benchmarks.run_benchmark --output-dir "$destino" --roles selector \
  --models qwen2.5:7b,qwen3:4b,qwen3:8b --num-ctx 8192 --warm-runs 3

python3 -m benchmarks.run_benchmark --output-dir "$destino" --roles selector \
  --models qwen2.5:7b,qwen3:4b,qwen3:8b --num-ctx 16384 --warm-runs 3

python3 -m benchmarks.run_benchmark --output-dir "$destino" --roles selector \
  --models qwen2.5:7b,qwen3:4b,qwen3:8b --num-ctx 8192 --chunk-chars 1000 \
  --chunk-overlap-seconds 15 --warm-runs 3
```

Usa la primera corrida como control para cada comparación. Después de seleccionar tamaño de bloque, compara 15 s contra 5 s de solapamiento en otra corrida manteniendo el resto fijo. Evalúa coincidencias, tiempo de los truncamientos, fallbacks y utilidad editorial antes de elegir un perfil. Reserva mayor contexto para el caso que lo necesita. La ventana real y la VRAM observada dependen del modelo, KV cache, imágenes y buffers. `ollama ps` complementa las lecturas puntuales con el reparto CPU/GPU que muestra el servidor.

Para medir la transición a visión y render, agrega `--roles pipeline --pipeline-vision-model qwen3-vl:4b --resource-report --render-workers 1`. Compara con dos workers manteniendo los modelos y demás parámetros fijos. `--keep-alive 30s` permite contrastar retención corta frente a cinco minutos. `--keep-alive 0` solicita liberar el modelo al final de cada petición. Úsalo en un servidor dedicado a la prueba. Interpreta las repeticiones tras una liberación según la residencia observada.

El reporte de recursos distingue la VRAM por modelo que Ollama informa de la memoria total usada en la tarjeta local, cuando Linux publica el dato. Son muestras puntuales antes y después de etapas. Ejecuta las pruebas con una carga de escritorio comparable y reserva memoria para VA-API, FFmpeg y otros programas. No se fija un modelo de producción a partir de un único fixture. [Retención y carga de modelos en Ollama](https://docs.ollama.com/faq).
