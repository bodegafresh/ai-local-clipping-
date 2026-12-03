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
