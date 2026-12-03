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
