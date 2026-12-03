# Así queda una carpeta de entrega

```text
clips/
├── clip_01.mp4      vídeo vertical terminado
├── clip_01.srt      subtítulos con tiempos relativos
├── clip_01.ass      estilo visual y karaoke
├── clip_01.txt      título, copy, enlace y comentario fijado
├── clip_01.json     metadatos del clip
├── clip_02.mp4
└── ...
clips.json           índice maestro con resumen, clips y tiempos
```

<div class="mt-4 card-glass text-sm">
  El MP4 se declara siempre como <strong>9:16, 1080x1920, orientación vertical</strong>, aunque el sistema avise si la fuente era horizontal.
</div>

<!--
Notas: build_output incluye source_path o url según corresponda, estilo_aplicado, resumen con general/temas/tono/audiencia, transcripción completa, clips con publicacion y rutas conditionally añadidas, advertencias, total_clips, video_referencia, tiempos. write_json usa UTF-8 e indent=2.
-->

---

# Un comando para la charla, otros para el día a día

```bash {1|2|3|4|all}
python3 -m pip install -e .
ollama pull qwen2.5:7b
ollama serve
clips grabacion.mp4 --render-dir clips --style auto
```

```bash
clips gameplay.mp4 --render-dir clips_gaming --style gaming
clips raw.mp4 --render-dir clips --diagram-zoom auto --split-webcam auto
clips raw.mp4 --transcript transcripcion.json --no-vision
```

<!--
Notas: Instalar con pip no instala ffmpeg, ffprobe, yt-dlp ni el ejecutable whisper; deben estar en PATH. Ollama necesita el modelo descargado y el servidor activo. --no-vision evita la fase multimodal y --no-polish-subtitles desactiva la corrección de subtítulos por clip. --transcript reutiliza una transcripción ya guardada.
-->

---

# Lo que el sistema NO promete

<div class="grid grid-cols-2 gap-3 mt-6 text-left text-xs">
  <div class="card-glass border-amber-500/40">
    <strong class="text-amber-400">No publica</strong>
    <p class="mt-1">Prepara textos y enlaces, pero no sube a redes ni agenda publicaciones.</p>
  </div>
  <div class="card-glass border-amber-500/40">
    <strong class="text-amber-400">No traduce</strong>
    <p class="mt-1">El flujo está pensado en español; <code>auto</code> detecta el idioma de entrada.</p>
  </div>
  <div class="card-glass border-amber-500/40">
    <strong class="text-amber-400">No mide viralidad</strong>
    <p class="mt-1">Las puntuaciones son juicios del modelo y de reglas, no datos reales de retención.</p>
  </div>
  <div class="card-glass border-amber-500/40">
    <strong class="text-amber-400">No elimina silencios</strong>
    <p class="mt-1">Los conserva para que palabra e imagen sigan sincronizadas.</p>
  </div>
  <div class="card-glass border-amber-500/40">
    <strong class="text-amber-400">No es web ni móvil</strong>
    <p class="mt-1">Es una herramienta de terminal: <code>clips</code> o <code>python3 -m clipper</code>.</p>
  </div>
  <div class="card-glass border-amber-500/40">
    <strong class="text-amber-400">No descarga playlists</strong>
    <p class="mt-1">yt-dlp se invoca con <code>--no-playlist</code>.</p>
  </div>
</div>

<!--
Notas: Sin Ollama el pipeline aborta con error claro. Sin modelo multimodal degrada a OpenCV o aviso. --clean-render-audio aparece en el parser pero no se usa en el código actual; conviene no presentarlo como funcionalidad activa. La documentación antigua menciona dos scripts que ya no existen: transcribir_y_elegir.py y renderizar_shorts.py.
-->

---

# Pequeñas verdades que hacen confiable el sistema

<div class="space-y-3 mt-6 text-left text-sm">
  <div class="card-glass"><strong class="text-sky-400">Los avisos también son resultado:</strong> VAAPI, modelos faltantes o SFX ausentes quedan en <code>advertencias</code>.</div>
  <div class="card-glass"><strong class="text-emerald-400">Los tiempos se corrigen:</strong> el modelo propone, el código ajusta a palabras reales y descarta solapes.</div>
  <div class="card-glass"><strong class="text-amber-400">El audio manda:</strong> pausas, énfasis y reacciones ayudan a decidir el corte.</div>
  <div class="card-glass"><strong class="text-purple-400">La imagen confirma:</strong> cuatro fotogramas evitan elegir un clip que empieza en un menú.</div>
</div>

<div class="mt-5 card-glass">
  La automatización no sustituye el criterio humano: deja una propuesta explicada, lista para revisar en minutos.
</div>

<!--
Notas: Cierre sugerido: enseñar clips.json y un clip_XX.txt en pantalla. Mostrar que cada título tiene reason, evidencia acústica y enlace al minuto. Eso convierte la herramienta en una caja negra auditable, no en un simple generador.
-->
