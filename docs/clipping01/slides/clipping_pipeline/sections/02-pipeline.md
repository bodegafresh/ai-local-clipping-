# El viaje completo en doce pasos

```mermaid
flowchart LR
    A["1. Entrada"] --> B["2. Perfil"]
    B --> C["3. Audio limpio"]
    C --> D["4. Transcripción"]
    D --> E["5. Enriquecimiento"]
    E --> F["6. Estilo y duración"]
    F --> G["7. Selección IA"]
    G --> H["8. Verificación visual"]
    H --> I["9. Encuadre"]
    I --> J["10. Subtítulos y efectos"]
    J --> K["11. Render"]
    K --> L["12. Entrega"]
    style A fill:#0f172a,stroke:#38bdf8,color:#e0f2fe
    style L fill:#064e3b,stroke:#34d399,color:#ecfdf5
```

<div class="mt-4 card-glass text-sm">
  Es una cadena, no un botón mágico: cada paso deja una pista de lo que hizo para que luego se pueda revisar.
</div>

<!--
Notas: En el CLI, estas etapas se corresponden con las etiquetas de StageTimer: descarga, duracion, perfil, audio_prep, whisper, audio_enrich, ollama_model_check, vision_model_check, ollama_texto, vision_llm, subtitle_polish, render_total y json_output.
-->

---

# Pasos 1 y 2: entrada y reconocimiento del terreno

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="text-sky-400 font-bold">Entrada</div>
    <p class="mt-2">Puede ser un archivo local o una URL de YouTube. Si es URL, <code>yt-dlp</code> descarga el vídeo sin playlist.</p>
    <p class="mt-2 text-slate-400">La URL original se guarda como fuente para generar enlaces al minuto exacto.</p>
  </div>
  <div class="card-glass">
    <div class="text-emerald-400 font-bold">Perfil</div>
    <p class="mt-2">El sistema pregunta: ¿cuánto dura?, ¿es vertical?, ¿cuántos fotogramas por segundo?, ¿hay mucha niebla?</p>
    <p class="mt-2 text-slate-400">Con eso decide audio, encuadre y si conviene restaurar imagen.</p>
  </div>
</div>

<div class="mt-5 card-glass border-amber-500/40">
  <strong class="text-amber-400">Dato clave:</strong> si la altura es mayor o igual que el ancho, el vídeo ya es vertical nativo y no hay que forzar un recorte.
</div>

<!--
Notas: probe_duration usa ffprobe sobre format=duration. probe_video_dimensions lee width y height. native_vertical = height >= width > 0. detect_noise_floor ejecuta volumedetect sobre el primer segundo; resolve_audio_mode elige studio si el piso está por debajo de -45 dB. resolve_enhance_mode activa fast cuando la altura es menor de 720; ai solo se mantiene en fuentes SD y depende de realesrgan-ncnn-vulkan.
-->

---

# Paso 3: limpiar el audio sin alterar el reloj

<div class="space-y-3 mt-6 text-left text-sm">
  <div class="card-glass">
    <strong class="text-sky-400">Perfil studio:</strong> filtrado suave y normalización. Conserva naturalidad y ambiente. Es obligatorio en vídeo vertical nativo y en gameplay.
  </div>
  <div class="card-glass">
    <strong class="text-emerald-400">Perfil noisy:</strong> recorta frecuencias, reduce ruido, realza la voz y comprime. Útil cuando se grabó con mucho ruido.
  </div>
  <div class="card-glass">
    <strong class="text-amber-400">Regla de oro:</strong> nunca se eliminan silencios. Si se quitaran, las palabras ya no coincidirían con la imagen.
  </div>
</div>

<div class="mt-5 card-glass">
  El audio limpio se calcula <strong>una sola vez</strong> y se reutiliza en cada clip con <code>-ss</code> y <code>-t</code>.
</div>

<!--
Notas: CLEAN_AUDIO_FILTER incluye highpass 90, lowpass 7800, afftdn nf=-22, equalizer 2800, compressor -22dB ratio 4 y dynaudnorm. STUDIO_AUDIO_FILTER = highpass 75, loudnorm I=-15 TP=-1.5 LRA=11, alimiter. VOCAL_BOOST_FILTER = highpass 100, lowpass 7500, volume 6dB, realces 2600/4500, compressor 5:1, dynaudnorm y alimiter. Demucs, si está disponible, mezcla voz 100% y ambiente 12% con weights=1 0.12.
-->

---

# Paso 4: convertir voz en texto con reloj

```mermaid
flowchart LR
    A["Audio limpio"] --> B["Whisper local"]
    B --> C["Segmentos"]
    B --> D["Palabras con inicio y fin"]
    C --> E["Transcript"]
    D --> E
    style E fill:#064e3b,stroke:#34d399,color:#ecfdf5
```

<div class="grid grid-cols-3 gap-3 mt-5 text-left text-xs">
  <div class="card-glass">
    <strong class="text-sky-400">backend faster</strong>
    <p>Rápido: <code>beam_size=1</code>, VAD con 750 ms y 250 ms de padding, más prompt técnico inicial.</p>
  </div>
  <div class="card-glass">
    <strong class="text-emerald-400">backend openai</strong>
    <p>Whisper clásico con marcas de palabra por palabra.</p>
  </div>
  <div class="card-glass">
    <strong class="text-amber-400">backend cli</strong>
    <p>Usa el ejecutable <code>whisper</code> del sistema.</p>
  </div>
</div>

<!--
Notas: transcribe_audio prueba los backends según --whisper-backend. faster-whisper usa compute_type float16 en cuda e int8 en cpu e initial_prompt con términos de programación, Linux y español de Chile. El modelo por defecto es --whisper-model medium. El objeto Transcript guarda idioma, duración y segmentos con Word(start,end,text). --transcript permite reutilizar una transcripción JSON y --transcript-out guarda la resultante.
-->

---

# Paso 5: escuchar también la emoción

El texto solo dice qué se dijo. El enriquecimiento añade cómo se dijo:

<div class="grid grid-cols-3 gap-3 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">[PAUSA x.xs]</div>
    <p class="mt-2">Hueco de 1,4 s o más antes del siguiente segmento.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">[ÉNFASIS ALTO]</div>
    <p class="mt-2">El volumen de la frase supera 1,35 veces la mediana.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-amber-400">[REACCIÓN/RISAS]</div>
    <p class="mt-2">Sube la energía justo después de la frase.</p>
  </div>
</div>

<div class="mt-5 card-glass">
  Estas etiquetas son pistas para el editor IA y para los efectos visuales. También se calculan picos de energía para elegir fotogramas y centrar el micro-zoom.
</div>

<!--
Notas: enrich_transcript_with_audio calcula RMS por segmento, mediana global y piso con percentil 20 de ventanas de 0.25 s. reaction_ratio = 1.4 y post-RMS hasta 2.5 s. peaks se usa en extract_keyframes_batch y viral_highlight_times.
-->

---

# Paso 6: elegir la personalidad editorial

<div class="grid grid-cols-4 gap-3 mt-6 text-left text-xs">
  <div class="card-glass"><strong class="text-sky-400">auto</strong><p class="mt-1">Detecta el género dominante.</p></div>
  <div class="card-glass"><strong class="text-emerald-400">humor</strong><p class="mt-1">Premisa, exageración y remate.</p></div>
  <div class="card-glass"><strong class="text-purple-400">noticias</strong><p class="mt-1">Titular y dato fuerte en los primeros 3 s.</p></div>
  <div class="card-glass"><strong class="text-amber-400">vender</strong><p class="mt-1">Problema, solución y llamada a la acción.</p></div>
  <div class="card-glass"><strong class="text-indigo-400">educar</strong><p class="mt-1">Problema y solución completos.</p></div>
  <div class="card-glass"><strong class="text-pink-400">debate</strong><p class="mt-1">Postura categórica y gancho inmediato.</p></div>
  <div class="card-glass border-emerald-500/40"><strong class="text-emerald-300">gaming</strong><p class="mt-1">Tensión, clímax y reacción en 20-42 s.</p></div>
  <div class="card-glass"><strong class="text-slate-300">Por defecto</strong><p class="mt-1">15-60 s, salvo gaming.</p></div>
</div>

<div class="mt-5 card-glass border-emerald-500/40">
  <strong>Detección automática de gaming:</strong> vídeo vertical nativo + exclamaciones cortas + energía/reacción alta.
</div>

<!--
Notas: STYLE_GUIDES define los ocho perfiles en ollama.py. resolve_duration_bounds devuelve 20/42 para gaming y 15/60 para el resto, respetando valores explícitos de CLI. detect_gaming_style exige vertical nativo, al menos una etiqueta dinámica y exclamaciones, frases cortas con ! o términos de GAMING_CUES.
-->

---

# Paso 7: el editor IA elige los momentos

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">Lee</div>
    <p class="mt-2">La transcripción con marcas de tiempo, las etiquetas acústicas y el perfil editorial.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">Devuelve</div>
    <p class="mt-2">Hasta cinco clips con inicio, fin, título, descripción, razón, puntuación y hashtags.</p>
  </div>
</div>

<div class="space-y-2 mt-5 text-left text-xs">
  <div class="card-glass">Transcripciones largas: bloques de 12000 caracteres y una segunda fase de ranking.</div>
  <div class="card-glass">Salida forzada en JSON; se toleran bloques de código y se limpia el texto.</div>
  <div class="card-glass">Si la IA no devuelve clips válidos, entra un fallback heurístico con palabras clave y exclamaciones.</div>
</div>

<!--
Notas: OllamaClient usa por defecto qwen2.5:7b en http://127.0.0.1:11434, keep_alive 5m, num_ctx 16384 y temperature 0.2. ranking_prompt usa temperature 0.1. polish_clip_subtitles corrige cada clip con response_format y temperature 0.1 antes de renderizar; --no-polish-subtitles lo desactiva. normalize_selection hace snap a palabras cercanas, respeta min/max duration, descarta clips cortos y dedupe con solapamiento >50%. list_models está cacheado y check_model avisa si falta ollama pull.
-->

---

# Paso 8: una segunda mirada sobre el vídeo

<div class="grid grid-cols-3 gap-3 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">Cuatro imágenes</div>
    <p class="mt-2">Inicio, pico de energía, parte media y cierre de cada candidato.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">Una sola llamada</div>
    <p class="mt-2">Hasta 32 fotogramas se extraen juntos a 384 px para no repetir trabajo.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-amber-400">Veredicto</div>
    <p class="mt-2">Ajusta tiempos hasta 2 s, puntúa lo visual y marca diagramas o webcams.</p>
  </div>
</div>

<div class="mt-5 card-glass">
  Sin modelo multimodal, el sistema intenta detectar diagramas con OpenCV. Si tampoco, avisa y sigue.
</div>

<!--
Notas: refine_candidates procesa solo los 8 primeros candidatos. La nota visual entra con peso 0.4 y la nota anterior con 0.6. prompt gaming penaliza menús, cargas e inventarios y prioriza acción y reacción. keep_alive también es 5m en /api/chat, con num_ctx 8192.
-->

---

# Pasos 9 y 10: preparar la imagen y el texto

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">Imagen</div>
    <p class="mt-2">Horizontal: se elige rostro, cuadro completo con fondo difuminado o recorte central.</p>
    <p class="mt-2">Vertical nativa: escalado directo a 1080x1920, sin trucos que destruyan la escena.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">Texto</div>
    <p class="mt-2">SRT con tiempos relativos al clip y ASS con estilo viral.</p>
    <p class="mt-2">Las muletillas aisladas se descartan para que no aparezcan como frases propias.</p>
  </div>
</div>

<div class="mt-5 card-glass">
  <strong class="text-slate-300">Resultado esperado:</strong> una persona hablando en un formato pensado para el móvil, con texto legible incluso sin sonido.
</div>

<!--
Notas: find_speaker_crop toma hasta 15 muestras con Haar cascades; confianza menor de 0.25 deriva a fit. fit usa boxblur=24:2. FILLER_TOKENS = ah, oh, eh, mm, mhm, um. subtitle_entries omite segmentos formados solo por muletillas; viral_word_timings también las omite.
-->

---

# Paso 11: fabricar el MP4

```mermaid
flowchart LR
    A["Vídeo original<br/>recortado"] --> D["FFmpeg"]
    B["Audio limpio<br/>reutilizado"] --> D
    C["ASS + SFX"] --> D
    D --> E["clip_XX.mp4<br/>AAC 192k / 48 kHz / estéreo"]
    style E fill:#064e3b,stroke:#34d399,color:#ecfdf5
```

<div class="grid grid-cols-2 gap-3 mt-5 text-left text-xs">
  <div class="card-glass"><strong class="text-sky-400">Dos en paralelo:</strong> el render usa un pool de 2 hilos.</div>
  <div class="card-glass"><strong class="text-emerald-400">Encoder:</strong> VAAPI si hay dispositivo y soporte; si falla, libx264.</div>
</div>

<!--
Notas: VAAPI usa -vaapi_device /dev/dri/renderD128, h264_vaapi -qp 20 -pix_fmt nv12 y format=nv12,hwupload. Fallback libx264 -preset veryfast -crf 20 -pix_fmt yuv420p. render_clip reintenta automáticamente con libx264 si VAAPI lanza ClipError. build_render_command añade -movflags +faststart.
-->

---

# Paso 12: entregar con explicación

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">Por clip</div>
    <p class="mt-2"><code>clip_01.mp4</code>, <code>.srt</code>, <code>.ass</code>, <code>.txt</code> y <code>.json</code>.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">Global</div>
    <p class="mt-2"><code>clips.json</code> con fuente, resumen, clips, avisos y tiempos por etapa.</p>
  </div>
</div>

<div class="mt-5 card-glass">
  Cada clip lleva enlace al minuto exacto: YouTube usa <code>&amp;t=N s</code> y youtu.be usa <code>?t=N s</code>. El texto también incluye un comentario fijado sugerido.
</div>

<!--
Notas: build_output guarda version=1, generado_en ISO UTC, formato 9:16, resolución 1080x1920, orientación vertical, textos por plataforma con límites de 150/220/100 caracteres, miniatura_tiempo = inicio + min(2.0, duración/4), rutas solo si existen, tiempos_segundos y tiempos_render_por_clip con face, layout_cv, subtitulos, ffmpeg_render y metadata.
-->
