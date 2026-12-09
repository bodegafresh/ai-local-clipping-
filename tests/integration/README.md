# Validación integral en Fedora

Ejecuta desde la raíz del repo con el mismo Python que ejecuta `clips`. Las pruebas ordinarias requieren NumPy y OpenCV. La integración simulada usa FFmpeg y FFprobe reales. Las pruebas reales adicionales requieren el servicio local y los modelos descargados. El video largo y los fixtures privados permanecen en Fedora.

```bash
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s tests/integration -v
command -v clips ffmpeg ffprobe ollama
ollama list
ollama ps
```

La integración separada inyecta Ctrl+C durante una petición HTTP lenta y durante la escritura parcial del segundo render. Comprueba que `--resume` conserva el bloque exitoso y el primer MP4. Incluye render educativo horizontal a vertical, gaming vertical nativo, límites de generación, exportaciones MP4/SRT/ASS/TXT/JSON y coherencia de publicaciones. El audio y los subtítulos se verifican por duración, streams y timestamps. La revisión perceptiva se realiza con clips reales.

## Casos con Ollama real

Ajusta las rutas locales antes de ejecutar. El validador crea un directorio de corrida bajo `--workspace` e imprime su ruta al inicio. La selección usa hasta cuatro clips. Los modos de render comprueban salida vertical, audio, duración, timestamps y metadatos sociales.

```bash
workspace="$HOME/Documentos/clips/validacion"
transcripcion="$HOME/Documentos/clips/transcripciones/HNgOKbmd0ug.json"
video="/ruta/local/HNgOKbmd0ug.mp4"
gaming="/ruta/local/gaming-vertical.mp4"
directo="/ruta/local/directo-completo.mp4"

# Selección sobre la transcripción real adjunta y su video local.
python3 tests/integration/validate_local.py "$video" \
  --workspace "$workspace" --transcript "$transcripcion" --mode selection

# Render educativo con visión local.
python3 tests/integration/validate_local.py "$video" \
  --workspace "$workspace" --transcript "$transcripcion" \
  --mode education --vision-model qwen3-vl:4b

# Gaming en fuente vertical. Usa Whisper si no se proporciona transcripción.
python3 tests/integration/validate_local.py "$gaming" \
  --workspace "$workspace" --mode gaming --vision-model qwen3-vl:4b

# Directo local de 90 a 120 minutos. Ajusta el presupuesto a la corrida planificada.
python3 tests/integration/validate_local.py "$directo" \
  --workspace "$workspace" --mode education --selection-budget 900
```

Para comprobar reanudación, cancela con Ctrl+C después de un bloque completo. Repite exactamente el comando e incorpora `--resume-run /ruta/del/directorio/impreso`. Haz otra corrida y cancela mientras se renderiza el segundo clip. Comprueba en `clips.run.json` los hits de selección y el primer clip con estado `reused`. El modo de validación usa un render a la vez. Con dos workers, los trabajos pendientes se cancelan y los que ya comenzaron pueden completar su publicación.

Revisa `clips.run.json` en cada caso. Una falla o cancelación no publica el JSON final de la corrida. Si se repite sobre un destino con publicaciones anteriores, esos archivos pueden pertenecer a una ejecución previa. Comprueba el estado del informe de la última corrida y los estados por clip antes de utilizar las salidas. Valida además cortes, encuadre, webcam, lectura de diagramas, movimiento, escucha y sincronía de labios. Para la publicación, verifica voz en primera o segunda persona, consistencia de idioma, fidelidad al tramo, CTA, hashtags y enlaces separados. Anota modelos, digest, versión de FFmpeg, perfil, memoria, duración y observaciones junto a cada ejecución.

Si hay menos fragmentos aptos de los solicitados, la corrida marca el resultado degradado. Si no queda ningún clip apto, termina con error. Si Ollama reporta falta de memoria, la selección conserva checkpoints y detiene las peticiones restantes del selector. Prueba primero con contexto 8k y un render simultáneo, manteniendo el modelo editorial o visual configurado explícitamente. Si VA-API falla y se completa el render en software, el informe indica `libx264` para ese clip.
