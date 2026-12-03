---
theme: default
colorSchema: dark
class: text-center
highlighter: shiki
transition: slide-left
title: Cómo funciona la fábrica de clips con IA local
---

# Cómo funciona la fábrica de clips con IA local

### De una grabación larga a piezas listas para publicar, sin salir del ordenador

<div v-motion :initial="{ opacity: 0, y: 24 }" :enter="{ opacity: 1, y: 0, transition: { duration: 500 } }" class="mt-8 inline-block card-glass text-sm text-slate-300">
  Charla para público general · Proyecto <strong class="text-sky-400">ai-local-clipping</strong> · Marco Cerda Veas
</div>

<!--
Notas: Esta charla no enseña a programar. Explica una idea sencilla: una grabación larga contiene muchos momentos buenos, pero nadie tiene tiempo de buscarlos y editarlos uno por uno. El proyecto construye una cadena de trabajo que hace ese trabajo en la propia máquina.
-->

---

# El problema: mucho material, poco tiempo

Una entrevista, un directo o un pódcast de una hora puede contener cinco o diez momentos excelentes. El trabajo pesado está en tres sitios:

<div class="grid grid-cols-3 gap-4 mt-8 text-left">
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 100 } }" class="card-glass border-sky-500/40">
    <div class="text-sky-400 font-bold text-lg">1. Buscar</div>
    <p class="text-sm text-slate-300 mt-2">Escuchar todo para encontrar la frase potente, la risa o el momento de acción.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 250 } }" class="card-glass border-emerald-500/40">
    <div class="text-emerald-400 font-bold text-lg">2. Adaptar</div>
    <p class="text-sm text-slate-300 mt-2">Convertir un vídeo ancho en vertical, con texto legible y buen sonido.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 400 } }" class="card-glass border-amber-500/40">
    <div class="text-amber-400 font-bold text-lg">3. Publicar</div>
    <p class="text-sm text-slate-300 mt-2">Preparar título, descripción, hashtags y enlace al minuto exacto.</p>
  </div>
</div>

<div class="mt-6 card-glass border-emerald-500/40">
  <strong class="text-emerald-400">La idea:</strong> automatizar los tres pasos con herramientas libres y modelos de IA que corren en local.
</div>

<!--
Notas: La IA local significa que el vídeo y la transcripción no se suben a un servicio de pago. La privacidad y el coste son parte del diseño, no un detalle secundario.
-->

---

# Lo que sale al final

El sistema no devuelve “un archivo misterioso”. Devuelve un paquete ordenado:

<div class="grid grid-cols-2 gap-4 mt-8 text-left">
  <div class="card-glass">
    <div class="text-sky-400 font-bold">clips.json</div>
    <p class="text-sm text-slate-300 mt-2">El índice maestro: resumen, clips elegidos, razones, textos, enlaces y tiempos de cada etapa.</p>
  </div>
  <div class="card-glass">
    <div class="text-emerald-400 font-bold">clip_01.mp4, clip_02.mp4…</div>
    <p class="text-sm text-slate-300 mt-2">Los vídeos verticales terminados, listos para Shorts, Reels o TikTok.</p>
  </div>
  <div class="card-glass">
    <div class="text-purple-400 font-bold">clip_01.srt y clip_01.txt</div>
    <p class="text-sm text-slate-300 mt-2">Subtítulos y texto de publicación con enlace al minuto exacto del vídeo original.</p>
  </div>
  <div class="card-glass">
    <div class="text-amber-400 font-bold">clip_01.json</div>
    <p class="text-sm text-slate-300 mt-2">Metadatos por clip: título corto, copy, hashtags, comentario fijado y timestamp.</p>
  </div>
</div>

<!--
Notas: El formato declared es 9:16, 1080x1920. El audio termina siempre en AAC, 192 kbps, 48 kHz y estéreo. Nunca se copia el audio original tal cual, porque eso puede romper compatibilidad o duración.
-->

---

# La cadena de montaje en una frase

```mermaid
flowchart LR
    A["Vídeo largo<br/>archivo o URL"] --> B["Escuchar<br/>Whisper"]
    B --> C["Entender y elegir<br/>Ollama"]
    C --> D["Verificar<br/>visión + OpenCV"]
    D --> E["Fabricar<br/>FFmpeg + Python"]
    E --> F["Entregar<br/>MP4 + textos + datos"]
    style A fill:#1e293b,stroke:#64748b,color:#f8fafc
    style B fill:#0f172a,stroke:#38bdf8,color:#38bdf8
    style C fill:#0f172a,stroke:#a855f7,color:#c4b5fd
    style D fill:#0f172a,stroke:#10b981,color:#6ee7b7
    style E fill:#0f172a,stroke:#f59e0b,color:#fcd34d
    style F fill:#064e3b,stroke:#34d399,color:#ecfdf5
```

<div class="mt-5 card-glass text-sm">
  <strong class="text-sky-400">Una sola orden</strong> pone en marcha toda la cadena: <code>clips video.mp4 --render-dir clips</code>
</div>

<!--
Notas: La presentación anterior hablaba de dos scripts separados. En el código real hay un único punto de entrada: el comando clips, definido en pyproject.toml como clipper.cli:main.
-->

---

# Cuatro oficios, cuatro herramientas

<div class="grid grid-cols-2 gap-4 mt-8 text-left text-sm">
  <div class="card-glass">
    <div class="text-sky-400 font-bold">El mensajero</div>
    <p><code>yt-dlp</code> trae el vídeo desde una URL. Si el archivo ya está en disco, simplemente lo usa.</p>
  </div>
  <div class="card-glass">
    <div class="text-purple-400 font-bold">El oído</div>
    <p><code>Whisper</code> convierte la voz en texto con la hora exacta de cada palabra.</p>
  </div>
  <div class="card-glass">
    <div class="text-emerald-400 font-bold">El editor creativo</div>
    <p><code>Ollama</code> lee la transcripción, elige momentos y escribe títulos y descripciones.</p>
  </div>
  <div class="card-glass">
    <div class="text-amber-400 font-bold">El operador de cámara</div>
    <p><code>FFmpeg</code> recorta, escala, añade subtítulos y exporta el MP4 final.</p>
  </div>
</div>

<div class="mt-6 card-glass border-emerald-500/40">
  Ninguna herramienta hace todo. Cada una hace una parte y pasa el resultado a la siguiente.
</div>

<!--
Notas: Esta separación es la clave de la arquitectura. Si mañana aparece un mejor modelo de voz, se cambia el bloque de transcripción sin rehacer el render. Si mejora el modelo visual, se cambia solo la verificación.
-->

---

# La arquitectura: seis habitaciones bien separadas

```mermaid
flowchart TB
    CLI["cli.py<br/>El director"] --> MEDIA["media.py<br/>Vídeo y audio"]
    CLI --> SCHEMA["schema.py<br/>Datos y textos"]
    CLI --> OLLAMA["ollama.py<br/>Editor local"]
    CLI --> VISION["vision.py<br/>Ojo multimodal"]
    CLI --> TRANS["transcribe.py<br/>Oído"]
    MEDIA --> TRANS
    MEDIA --> ENRICH["audio_enrich.py<br/>Señales acústicas"]
    TRANS --> ENRICH
    ENRICH --> OLLAMA
    OLLAMA --> VISION
    VISION --> SCHEMA
    SCHEMA --> OUT["clips.json + textos"]
    MEDIA --> RENDER["MP4 + SRT + ASS"]
    SCHEMA --> RENDER
    style CLI fill:#1e293b,stroke:#38bdf8,color:#f8fafc
    style OUT fill:#064e3b,stroke:#34d399,color:#ecfdf5
    style RENDER fill:#064e3b,stroke:#f59e0b,color:#fef3c7
```

<div class="mt-4 card-glass text-sm">
  El usuario habla con <strong>un único director</strong>: el comando <code>clips</code>. Los demás módulos no compiten entre sí; cada uno entrega un resultado al siguiente.
</div>

<!--
Notas: Punto de entrada: pyproject.toml declara clips = clipper.cli:main. También existe python3 -m clipper. cli.main crea un directorio temporal ai-local-clipping-XXXX, llama a _run y lo borra salvo --keep-workdir.
-->

---

# Responsabilidades: el reparto de trabajo

<div class="grid grid-cols-2 gap-3 mt-6 text-left text-xs">
  <div class="card-glass">
    <div class="font-bold text-sky-400">cli.py</div>
    <p>Ordena las etapas, mide tiempos, lanza dos renders en paralelo y escribe el JSON final.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-purple-400">media.py</div>
    <p>Descarga, mide, limpia audio, construye filtros, elige encoder y ejecuta FFmpeg.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">transcribe.py</div>
    <p>Convierte el audio en segmentos, palabras y tiempos con Whisper.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-amber-400">audio_enrich.py</div>
    <p>Añade etiquetas de pausa, énfasis y reacción leyendo la energía del audio.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-indigo-400">schema.py</div>
    <p>Limpia lo que devuelve la IA, genera subtítulos y ensambla textos y metadatos.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-pink-400">ollama.py y vision.py</div>
    <p>Seleccionan clips, ajustan tiempos y detectan diagramas o webcams.</p>
  </div>
</div>

<!--
Notas: framing.py es el apoyo que detecta rostros con Haar cascades. tests/test_clipper.py contiene 56 pruebas que cubren filtros, esquemas, audio, VAAPI, vertical nativo, gaming y muletillas.
-->

---

# El contrato entre bloques

<div class="grid grid-cols-3 gap-4 mt-8 text-left text-sm">
  <div class="card-glass">
    <div class="text-sky-400 font-bold">Transcript</div>
    <p class="mt-2">Texto con segmentos, palabras y sus segundos exactos. Es la “hoja de ruta” del vídeo.</p>
  </div>
  <div class="card-glass">
    <div class="text-emerald-400 font-bold">ClipCandidate</div>
    <p class="mt-2">Una propuesta de corte: inicio, fin, título, razón, puntuación y textos listos.</p>
  </div>
  <div class="card-glass">
    <div class="text-amber-400 font-bold">clips.json</div>
    <p class="mt-2">El producto final: resumen, clips, rutas a archivos, avisos y tiempos medidos.</p>
  </div>
</div>

<div class="mt-6 card-glass">
  <strong>Pensarlo como una cocina:</strong> el <em>Transcript</em> es la receta leída, el <em>ClipCandidate</em> es el plato decidido y el <em>clips.json</em> es la bandeja servida.
</div>

<!--
Notas: Transcript.from_dict acepta claves en español o inglés. normalize_selection sanea cada ClipCandidate: ajusta inicio/fin a palabras cercanas con snapping de ±1.5 s, recorta a max_duration, extiende a min_duration y descarta duplicados con solapamiento superior al 50%.
-->

---

# ¿Por qué separar tanto el trabajo?

<div class="space-y-3 mt-6 text-left text-sm">
  <div class="card-glass">
    <strong class="text-sky-400">Cambiar sin romper:</strong> si aparece mejor modelo de voz, se sustituye solo <code>transcribe.py</code>.
  </div>
  <div class="card-glass">
    <strong class="text-emerald-400">Degradar con gracia:</strong> si no hay modelo visual, el sistema sigue con OpenCV o con avisos; no se detiene.
  </div>
  <div class="card-glass">
    <strong class="text-amber-400">Explicar cada decisión:</strong> el JSON guarda razones, evidencia acústica y puntuaciones.
  </div>
  <div class="card-glass">
    <strong class="text-purple-400">Medir de verdad:</strong> <code>StageTimer</code> registra descarga, audio, whisper, Ollama, visión, render y total.
  </div>
</div>

<!--
Notas: Las degradaciones quedan en la lista warnings del JSON: sin modelo multimodal, VAAPI fallido, SFX ausentes, restauración IA no disponible, etc. El sistema prefiere entregar un resultado imperfecto y avisar antes que fallar por completo.
-->


---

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
Notas: En el CLI, estas etapas se corresponden con las etiquetas de StageTimer: descarga, duracion, perfil, audio_prep, whisper, audio_enrich, ollama_model_check, vision_model_check, ollama_texto, vision_llm, render_total y json_output.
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


---

# La magia del 9:16 no siempre es magia

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass border-emerald-500/40">
    <div class="font-bold text-emerald-400">Vídeo ya vertical</div>
    <p class="mt-2">Si la fuente mide más alto que ancho, se escala directo a 1080x1920.</p>
    <p class="mt-2 text-slate-400">No se recorta, no se desfoca, no se inventa fondo y no se pierde acción.</p>
  </div>
  <div class="card-glass border-sky-500/40">
    <div class="font-bold text-sky-400">Vídeo horizontal</div>
    <p class="mt-2">Se decide entre rostro, recorte central o cuadro completo sobre fondo difuminado.</p>
    <p class="mt-2 text-slate-400">La detección de rostro decide con una confianza mínima de 0,25.</p>
  </div>
</div>

<div class="mt-5 card-glass">
  <strong class="text-amber-400">Decisión de diseño:</strong> en vertical nativo se desactivan también Pan &amp; Scan, split-webcam, micro-zoom y demucs para conservar el aspecto original.
</div>

<!--
Notas: build_video_filter con native_vertical=True devuelve scale=1080:1920:flags=lanczos,setsar=1 y solo añade subtítulos y barra de progreso. build_video_filter_complex devuelve None para vertical nativa, por lo que no se usa filter_complex de diagrama/webcam. TARGET_RATIO = 9/16.
-->

---

# Cuando el contenido es una pantalla: Pan & Scan

```mermaid
flowchart LR
    A["0 - 2,5 s<br/>diagrama completo"] --> B["2,5 s - fin-3,5 s<br/>recorrido 1,75x"]
    B --> C["Últimos 3,5 s<br/>vista completa"]
    style A fill:#0f172a,stroke:#38bdf8,color:#e0f2fe
    style B fill:#0f172a,stroke:#f59e0b,color:#fef3c7
    style C fill:#064e3b,stroke:#34d399,color:#ecfdf5
```

<div class="grid grid-cols-3 gap-3 mt-5 text-left text-xs">
  <div class="card-glass"><strong class="text-sky-400">Contexto:</strong> 2,5 segundos para entender la diapositiva.</div>
  <div class="card-glass"><strong class="text-amber-400">Zoom:</strong> 1,75 veces, con movimiento horizontal gradual.</div>
  <div class="card-glass"><strong class="text-emerald-400">Cierre:</strong> 3,5 segundos finales sin recortar bordes.</div>
</div>

<!--
Notas: DIAGRAM_CONTEXT_SECONDS=2.5, DIAGRAM_CLOSE_SECONDS=3.5, DIAGRAM_ZOOM=1.75. El ROI normalizado se recorta a [0,1]. Se usa force_original_aspect_ratio=decrease y pad=1080:1920:(ow-iw)/2:(oh-ih)/2 para no perder bordes. Los movimientos usan trunc(.../2)*2 para dimensiones pares.
-->

---

# Si además aparece una webcam

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">Lienzo dividido</div>
    <p class="mt-2">La presentación ocupa 1080x960 centrada en la zona media.</p>
    <p class="mt-2">La webcam se coloca arriba a 440x260.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">Detalle visual</div>
    <p class="mt-2">Borde menta <code>0x91EBCB</code> de 2 píxeles.</p>
    <p class="mt-2">Posición por defecto: esquina inferior derecha si no hay detección.</p>
  </div>
</div>

<div class="mt-5 card-glass">
  El modelo multimodal marca la esquina; OpenCV sirve como respaldo. El modo <code>on</code> fuerza el efecto y <code>off</code> lo desactiva.
</div>

<!--
Notas: WEBCAM_WIDTH=440, WEBCAM_HEIGHT=260, WEBCAM_Y=150, DIAGRAM_Y=440, DIAGRAM_HEIGHT=960, DIAGRAM_BORDER_COLOR=0x91EBCB@0.95. parse_visual_layout acepta posiciones bottom-right, bottom-left, top-right, top-left y none. En vertical nativa este bloque se omite.
-->

---

# Subtítulos que se ven sin audio

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">Hook inicial</div>
    <p class="mt-2">Tarjeta oscura de 0,00 a 3,80 s con el gancho en mayúsculas.</p>
    <p class="mt-2">Blanco y últimas dos palabras en menta.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">Karaoke</div>
    <p class="mt-2">Grupos de 4 a 6 palabras, máx. 34 caracteres; colores alternos menta y azul.</p>
    <p class="mt-2">Cada palabra se ilumina al ritmo de la voz.</p>
  </div>
</div>

<div class="mt-5 card-glass text-xs">
  Escalada suave 96 → 100 en 90 ms · pausa máxima entre grupos 0,45 s · cola de lectura 0,45 s y mínimo 1,25 s · SRT independiente con tiempos relativos al clip.
</div>

<!--
Notas: ass_from_transcript genera estilos HookBanner y Default en PlayRes 1080x1920. HookBanner usa DejaVu Sans 54, color &H00FFFFFF, fondo &H2810141D; Default usa 68, colores &H00CBEB91 y &H0000E5FF. _hook_text toma hasta 5 palabras del título si no hay hook. readable_subtitle_entries agrupa 4-6 palabras con READABLE_MAX_CHARS=34, READABLE_WRAP_CHARS=20 y READABLE_PAUSE_SECONDS=0.45; MIN_DISPLAY_SECONDS=1.25 y HOLD_TAIL=0.45. group_viral_words ya no se usa en ass_from_transcript.
-->

---

# Los pequeños detalles que retienen la mirada

<div class="grid grid-cols-4 gap-3 mt-6 text-left text-xs">
  <div class="card-glass"><strong class="text-sky-400">Micro-zoom</strong><p class="mt-1">Hasta 1,12x en énfasis y pausas; máximo 4 ventanas separadas 2,5 s.</p></div>
  <div class="card-glass"><strong class="text-emerald-400">Barra</strong><p class="mt-1">Arriba, 6 px de alto, avance en menta.</p></div>
  <div class="card-glass"><strong class="text-amber-400">SFX</strong><p class="mt-1">whoosh al inicio, pop y ding en picos, bass drop antes de pausa.</p></div>
  <div class="card-glass"><strong class="text-purple-400">Mezcla</strong><p class="mt-1">Efectos a -14 dB sobre la voz; si falta un WAV, se omiten.</p></div>
</div>

<div class="mt-5 card-glass">
  Todo esto se puede apagar con <code>--viral-fx off</code>. El objetivo es acompañar la información, no taparla.
</div>

<!--
Notas: _microzoom_filter dejó de usar zoompan; usa scale con eval=frame y flags=bilinear hasta 1+min(0.12, combined), luego escala final a 1080x1920 con lanczos. PROGRESS_Y=0 y PROGRESS_HEIGHT=6. SFX_LEVEL_DB=-14. bass_drop solo en humor/debate. Nota: assets en `assets/sfx`.
-->

---

# Audio final: natural o realzado

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass border-emerald-500/40">
    <div class="font-bold text-emerald-400">studio</div>
    <p class="mt-2">Cadena transparente: filtro suave, loudnorm y limitador.</p>
    <p class="mt-2 text-slate-400">Ideal para juegos y vídeos limpios; mantiene ambiente y disparos.</p>
  </div>
  <div class="card-glass border-sky-500/40">
    <div class="font-bold text-sky-400">noisy</div>
    <p class="mt-2">Voz al frente: realce de 2,6 y 4,5 kHz, compresión y normalización.</p>
    <p class="mt-2 text-slate-400">Ideal para pódcast grabados con ruido de fondo.</p>
  </div>
</div>

<div class="mt-5 card-glass">
  Sale siempre como <strong>AAC 192k, 48 kHz, estéreo</strong>. Nunca se copia la pista original sin recodificar.
</div>

<!--
Notas: render_audio_filter devuelve anull con --no-vocal-boost. STUDIO_AUDIO_FILTER = highpass=f=75,loudnorm=I=-15:TP=-1.5:LRA=11,alimiter=limit=0.95. VOCAL_BOOST_FILTER incluye volume=6dB. output AAC -b:a 192k -ac 2 -ar 48000. build_sfx_filter usa amix=inputs=N:duration=first:normalize=0.
-->


---

# La IA no decide sola: recibe un guion

El prompt de selección no dice “hazlo viral”. Da instrucciones concretas:

<div class="space-y-3 mt-6 text-left text-sm">
  <div class="card-glass"><strong class="text-sky-400">Perfil editorial:</strong> humor, noticias, venta, educación, debate o gaming.</div>
  <div class="card-glass"><strong class="text-emerald-400">Duración:</strong> entre 15 y 60 s, o entre 20 y 42 s en gaming.</div>
  <div class="card-glass"><strong class="text-amber-400">Evidencia:</strong> pausas, énfasis y reacciones detectadas en el audio.</div>
  <div class="card-glass"><strong class="text-purple-400">Salida:</strong> JSON con título, descripción, razón, puntuación, gancho y hashtags.</div>
</div>

<div class="mt-5 card-glass">
  Después, el código corrige los tiempos, elimina duplicados y descarta propuestas inválidas. La creatividad se revisa con reglas.
</div>

<!--
Notas: selection_prompt inyecta STYLE_GUIDES, total_duration, rango y format_transcript con marcas [inicio-fin]. SYSTEM_PROMPT exige JSON. _parse_json tolera fences ```json. OllamaClient.generate usa keep_alive 5m y format=RESPONSE_FORMAT. normalize_selection usa snap_range dentro de ±1.5 s sobre palabras cercanas.
-->

---

# Videos largos: dividir para no perder hilo

```mermaid
flowchart LR
    A["Transcripción larga"] --> B["Bloque 1"]
    A --> C["Bloque 2"]
    A --> D["Bloque N"]
    B --> E["Candidatos"]
    C --> E
    D --> E
    E --> F["Ranking final"]
    F --> G["Clips elegidos"]
    style G fill:#064e3b,stroke:#34d399,color:#ecfdf5
```

<div class="grid grid-cols-3 gap-3 mt-5 text-left text-xs">
  <div class="card-glass"><strong>12000</strong><p>caracteres por bloque.</p></div>
  <div class="card-glass"><strong>max(clips*2, 8)</strong><p>candidatos por bloque.</p></div>
  <div class="card-glass"><strong>Dedupe</strong><p>descarta solapamientos mayores al 50 %.</p></div>
</div>

<!--
Notas: chunk_transcript cuenta len(texto)+24 por segmento. analyze_transcript usa summary_prompt por bloque y ranking_prompt al final. Si el ranking falla, dedupe_candidates sobre todos los candidatos. normalize_selection recorta a max_duration y extiende a min_duration.
-->

---

# La visión también tiene lista de chequeo

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">Observa</div>
    <p class="mt-2">Inicio, pico, desarrollo y cierre. Describe coherencia emocional y atractivo visual.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">Corrige</div>
    <p class="mt-2">Mueve inicio y fin hasta 2 s, puntúa y marca regiones de diagrama o webcam.</p>
  </div>
</div>

<div class="mt-5 card-glass border-amber-500/40">
  En gaming penaliza menús, pantallas de carga e inventarios. Prioriza disparos, movimiento y reacción.
</div>

<!--
Notas: find_vision_model busca qwen3-vl, qwen2-vl, llava, vision o vl. extract_keyframes_batch produce clip_XX_frame_N.png con scale=384:-2 en una sola llamada. refine_candidates mezcla 0.6 de nota previa y 0.4 de score_visual. detect_layout_cv usa Canny(60,160), rectángulos >=3 o densidad >0.035.
-->

---

# Velocidad sin presumir cifras falsas

<div class="grid grid-cols-2 gap-4 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">Menos llamadas</div>
    <p class="mt-2">Audio limpio una vez, keyframes agrupados y modelos con <code>keep_alive=5m</code>.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">Trabajo en paralelo</div>
    <p class="mt-2">Dos clips se renderizan a la vez; Whisper usa VAD y búsqueda corta.</p>
  </div>
</div>

<div class="mt-5 card-glass">
  No hay un número fijo de “veces más rápido”. El propio comando mide cada etapa en cada ejecución y lo guarda en <code>clips.json</code>.
</div>

<!--
Notas: StageTimer.mark imprime Tiempo <etiqueta>: X.XXs. output.tiempos_segundos guarda el global; output.tiempos_render_por_clip guarda face, layout_cv, subtitulos, ffmpeg_render y metadata por clip. Evita citar benchmarks no versionados en el repo.
-->

---

# Cómo se sabe que funciona

<div class="grid grid-cols-3 gap-3 mt-6 text-left text-sm">
  <div class="card-glass">
    <div class="font-bold text-sky-400">Pruebas</div>
    <p class="mt-2"><code>python3 -m pytest -q</code>: 56 pruebas sobre filtros, audio, esquemas y estilos.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-emerald-400">Render real</div>
    <p class="mt-2">Vídeo vertical sintético exportado a 1080x1920 con AAC 192k y 48 kHz.</p>
  </div>
  <div class="card-glass">
    <div class="font-bold text-amber-400">Inspección</div>
    <p class="mt-2"> El analizador visual local confirmó los fotogramas y el audio del clip generado.</p>
  </div>
</div>

<div class="mt-5 card-glass">
  La meta no es “que no salte error”, sino que cada salida tenga una explicación y una ruta verificable.
</div>

<!--
Notas: git diff --check quedó limpio. Las pruebas cubren is_vertical, filtros nativos, prompts gaming, detección automática, muletillas, source URL, VAAPI, audio y transcripción. No se hizo commit.
-->


---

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


---

# Para llevarse a casa

<div class="grid grid-cols-3 gap-4 mt-8 text-left text-sm">
  <div class="card-glass border-sky-500/40">
    <div class="text-sky-400 font-bold">Local</div>
    <p class="mt-2">El contenido no necesita subir a la nube. La IA y el vídeo se procesan en el ordenador.</p>
  </div>
  <div class="card-glass border-emerald-500/40">
    <div class="text-emerald-400 font-bold">Modular</div>
    <p class="mt-2">Cada bloque tiene una responsabilidad clara y puede degradarse sin romper todo el sistema.</p>
  </div>
  <div class="card-glass border-amber-500/40">
    <div class="text-amber-400 font-bold">Medible</div>
    <p class="mt-2">El propio comando imprime cuánto tarda cada etapa y lo guarda en el JSON final.</p>
  </div>
</div>

<div v-motion :initial="{ opacity: 0, scale: 0.96 }" :enter="{ opacity: 1, scale: 1, transition: { delay: 400 } }" class="mt-8 card-glass">
  <span class="text-lg font-bold">Preguntas y demostración en vivo</span>
</div>

<!--
Notas: Cierre sugerido: recordar que la automatización no sustituye el criterio humano; prepara una propuesta lista para revisar y publicar. Lo interesante es que el sistema explica por qué eligió cada clip y deja el enlace al minuto original.
-->
