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
