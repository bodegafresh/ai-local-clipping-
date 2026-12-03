---
theme: default
colorSchema: dark
class: text-center
highlighter: shiki
transition: slide-left
title: Descubriendo el Clipping con IA Local y Monetización en Redes
---

<div v-motion :initial="{ opacity: 0, y: 24 }" :enter="{ opacity: 1, y: 0, transition: { duration: 500 } }" class="mt-8">

# Fábrica de Clips con IA Local 🎬🤖

### De una transmisión larga a contenido viral multiplataforma: **automatización 100 % gratuita** y monetización inteligente

<div class="mt-8 inline-block card-glass text-sm text-slate-300">
  Por <strong class="text-sky-400">Marco Cerda Veas</strong> (<code>@bodegafresh_dev</code>) · <em>En vivo desde Fedora Linux</em>
</div>

</div>

---

# Objetivos del Directo de Hoy 🎯

¿Qué buscamos lograr al terminar esta sesión en vivo?

<div class="grid grid-cols-3 gap-4 mt-8 text-left">
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 100, duration: 400 } }" class="card-glass border-sky-500/40">
    <div class="text-sky-400 font-bold text-lg">1. Independencia</div>
    <p class="text-sm text-slate-300 mt-2">Eliminar suscripciones mensuales de edición usando <strong>IA local y software libre</strong> en nuestra propia PC.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 250, duration: 400 } }" class="card-glass border-emerald-500/40">
    <div class="text-emerald-400 font-bold text-lg">2. Escalabilidad</div>
    <p class="text-sm text-slate-300 mt-2">Multiplicar el alcance: transformar <strong>1 hora de directo</strong> en decenas de piezas cortas de alto impacto.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 400, duration: 400 } }" class="card-glass border-amber-500/40">
    <div class="text-amber-400 font-bold text-lg">3. Prueba Real</div>
    <p class="text-sm text-slate-300 mt-2">Instalar y configurar cada herramienta desde cero hasta obtener <strong>clips reales terminados</strong> en pantalla.</p>
  </div>
</div>

---

# El Plan de Acción: Contenido + Monetización 📈💰

¿Por qué automatizar los cortes es el motor central para crecer y monetizar en redes?

```mermaid
flowchart LR
    LIVE["🎙️ 1. Contenido Pilar<br/>(Directo / Podcast)"] --> IA["🤖 2. Fábrica IA Local<br/>(Extracción de clips)"]
    IA --> DIST["📱 3. Distribución<br/>(Shorts · Reels · TikTok)"]
    DIST --> AUD["👥 4. Audiencia<br/>(Tráfico diario)"]
    AUD --> MON["💰 5. Monetización<br/>(AdSense · Servicios)"]

    style LIVE fill:#1e293b,stroke:#64748b,color:#f8fafc
    style IA fill:#0f172a,stroke:#38bdf8,color:#38bdf8
    style DIST fill:#0f172a,stroke:#a855f7,color:#a855f7
    style AUD fill:#0f172a,stroke:#10b981,color:#10b981
    style MON fill:#064e3b,stroke:#f59e0b,color:#fef3c7
```

<div class="grid grid-cols-3 gap-3 mt-5 text-left text-xs">
  <div v-motion :initial="{ opacity: 0, y: 15 }" :enter="{ opacity: 1, y: 0, transition: { delay: 150 } }" class="card-glass">
    <strong class="text-sky-400">Embudo de Atención:</strong> Los videos cortos atraen público nuevo todos los días hacia el canal principal.
  </div>
  <div v-motion :initial="{ opacity: 0, y: 15 }" :enter="{ opacity: 1, y: 0, transition: { delay: 300 } }" class="card-glass">
    <strong class="text-emerald-400">Consistencia sin Burnout:</strong> Publicar 2 a 3 clips diarios sin pasar horas editando manualmente.
  </div>
  <div v-motion :initial="{ opacity: 0, y: 15 }" :enter="{ opacity: 1, y: 0, transition: { delay: 450 } }" class="card-glass">
    <strong class="text-amber-400">Múltiples Ingresos:</strong> Requisitos de horas/vistas más rápidos, productos digitales y servicios tech.
  </div>
</div>

---

# ¿Qué es el "Clipping" y qué vamos a construir? ✂️

Es tomar una conversación larga y extraer **píldoras verticales de 45 a 60 segundos** optimizadas para retención:

<div class="grid grid-cols-2 gap-4 mt-6 text-left">
  <div v-motion :initial="{ opacity: 0, x: -20 }" :enter="{ opacity: 1, x: 0, transition: { delay: 100 } }" class="card-glass">
    <div class="text-sky-400 font-bold text-lg">🎯 Detección inteligente</div>
    <p class="text-sm text-slate-300 mt-1">Encontrar los momentos más atractivos y ganchos iniciales sin revisar todo el video a mano.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, x: 20 }" :enter="{ opacity: 1, x: 0, transition: { delay: 200 } }" class="card-glass">
    <div class="text-emerald-400 font-bold text-lg">📱 Formato vertical (9:16)</div>
    <p class="text-sm text-slate-300 mt-1">Adaptado a pantallas de celular con encuadre centrado en quien habla.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, x: -20 }" :enter="{ opacity: 1, x: 0, transition: { delay: 300 } }" class="card-glass">
    <div class="text-purple-400 font-bold text-lg">💬 Subtítulos dinámicos</div>
    <p class="text-sm text-slate-300 mt-1">Texto que aparece y se ilumina al ritmo exacto de cada palabra para retener sin audio.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, x: 20 }" :enter="{ opacity: 1, x: 0, transition: { delay: 400 } }" class="card-glass">
    <div class="text-amber-400 font-bold text-lg">🏠 100 % en local</div>
    <p class="text-sm text-slate-300 mt-1">Cero suscripciones en dólares, sin marcas de agua y privacidad total de tus archivos.</p>
  </div>
</div>

---

# El Mapa del Viaje: ¿Cómo viaja el video por nuestro PC? 🗺️

Así se conectan las **4 herramientas open source** que vamos a ir descubriendo e instalando una por una:

```mermaid
flowchart LR
    A["🎥 Video Largo<br/>(YouTube / Grabación)"] --> B["📥 1. yt-dlp<br/>Descarga fuente"]
    B --> C["👂 2. faster-whisper<br/>Audio a Texto + Tiempos"]
    C --> D["🧠 3. Ollama (LLM Local)<br/>Elige los mejores clips"]
    D --> E["🎬 4. FFmpeg + Python<br/>Recorte 9:16 + Subtítulos"]
    E --> F["📱 Shorts / Reels<br/>Listos para publicar"]

    style A fill:#1e293b,stroke:#64748b,color:#f8fafc
    style B fill:#0f172a,stroke:#38bdf8,color:#38bdf8
    style C fill:#0f172a,stroke:#a855f7,color:#a855f7
    style D fill:#0f172a,stroke:#10b981,color:#10b981
    style E fill:#0f172a,stroke:#f59e0b,color:#f59e0b
    style F fill:#064e3b,stroke:#34d399,color:#ecfdf5
```

<div v-motion :initial="{ opacity: 0, y: 15 }" :enter="{ opacity: 1, y: 0, transition: { delay: 300 } }" class="mt-5 card-glass text-sm text-slate-200">
  💡 <strong>Clave del diseño:</strong> Cada pieza es modular. Si mañana sale un modelo de IA mejor, cambiamos solo ese bloque sin rehacer el resto.
</div>

---

# Nuestro Laboratorio de Pruebas 🖥️

Para ejecutar inteligencia artificial y transmitir en vivo al mismo tiempo, esta es la base de hardware en **Fedora Linux**:

<div class="grid grid-cols-2 gap-4 mt-6 text-left">
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 100 } }" class="card-glass border-sky-500/40">
    <div class="text-sky-400 font-bold text-base">🧠 Intel Core i7-12700K (20 hilos)</div>
    <p class="text-xs text-slate-300 mt-1"><em>El director de orquesta:</em> maneja OBS, seguimiento de cámara y cortes de video sin trabarse.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 200 } }" class="card-glass border-emerald-500/40">
    <div class="text-emerald-400 font-bold text-base">🚀 AMD Radeon RX 6700 / 6750 XT</div>
    <p class="text-xs text-slate-300 mt-1"><em>El motor de la IA:</em> acelera la transcripción de audio y el modelo de lenguaje local.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 300 } }" class="card-glass border-indigo-500/40">
    <div class="text-indigo-400 font-bold text-base">📚 64 GB RAM DDR5</div>
    <p class="text-xs text-slate-300 mt-1"><em>La mesa de trabajo:</em> permite tener abierto OBS, código y modelos pesados en memoria.</p>
  </div>
  <div v-motion :initial="{ opacity: 0, y: 20 }" :enter="{ opacity: 1, y: 0, transition: { delay: 400 } }" class="card-glass border-amber-500/40">
    <div class="text-amber-400 font-bold text-base">⚡ SSD NVMe 2 TB + GoPro HERO11</div>
    <p class="text-xs text-slate-300 mt-1"><em>Velocidad y captura:</em> lectura/exportación ultrarrápida y cámara conectada directo por USB.</p>
  </div>
</div>

---

# Paso 1 y 2: Escuchar y Entender el Contenido 👂🧠

Antes de cortar un solo segundo de video, necesitamos que la máquina **entienda de qué estamos hablando**:

<div class="space-y-3 mt-5 text-left">
  <div v-motion :initial="{ opacity: 0, x: -25 }" :enter="{ opacity: 1, x: 0, transition: { delay: 100 } }" class="card-glass">
    <strong class="text-sky-400">1. Instalación de <code>yt-dlp</code> y <code>FFmpeg</code>:</strong> Nuestras herramientas base para traer el video y separar una pista de audio limpia.
  </div>
  <div v-motion :initial="{ opacity: 0, x: -25 }" :enter="{ opacity: 1, x: 0, transition: { delay: 250 } }" class="card-glass">
    <strong class="text-purple-400">2. Descubriendo <code>faster-whisper</code>:</strong> Un modelo de IA de reconocimiento de voz local que genera un mapa con <strong>cada palabra y su segundo exacto</strong>.
  </div>
  <div v-motion :initial="{ opacity: 0, x: -25 }" :enter="{ opacity: 1, x: 0, transition: { delay: 400 } }" class="card-glass">
    <strong class="text-emerald-400">3. Descubriendo <code>Ollama</code>:</strong> Nuestro editor creativo local. Lee la transcripción y detecta dónde empieza y termina cada idea potente con un título llamativo.
  </div>
</div>

---

# Paso 3: ¿Cómo se fabrica el Clip Final por dentro? 🎬

Una vez que la IA nos dice *"corta del minuto 04:12 al 04:58"*, ocurre esta transformación automática:

```mermaid
flowchart LR
    IN["🎬 Segmento Original<br/>(16:9 Horizontal)"] --> V["📐 Recorte Vertical (9:16)<br/>Centrado en el hablante"]
    IN --> S["💬 Subtítulos (.ass)<br/>Colores palabra por palabra"]
    V --> MIX["⚙️ Ensamblaje Final<br/>con FFmpeg"]
    S --> MIX
    MIX --> OUT["✅ Clip Terminado<br/>(.mp4 listo)"]

    style IN fill:#1e293b,stroke:#64748b,color:#f8fafc
    style V fill:#0f172a,stroke:#38bdf8,color:#38bdf8
    style S fill:#0f172a,stroke:#a855f7,color:#a855f7
    style MIX fill:#0f172a,stroke:#f59e0b,color:#f59e0b
    style OUT fill:#064e3b,stroke:#34d399,color:#ecfdf5
```

<div class="mt-4 text-left max-w-2xl mx-auto">

```bash {1|2|3|all}
# Pipeline automatizado en 3 pasos:
yt-dlp -f "bestvideo+bestaudio" <URL_VIDEO> -o raw.mp4
python transcribir_y_elegir.py raw.mp4   # Whisper + Ollama -> clips.json
python renderizar_shorts.py raw.mp4      # FFmpeg 9:16 + Subtítulos .ass
```

</div>

---

# La Ruta de Hoy: De Cero a Resultado Real 🚀

Así iremos avanzando en vivo paso a paso hasta tener nuestros clips listos:

<div class="grid grid-cols-2 gap-3 mt-5 text-left text-sm">
  <div v-motion :initial="{ opacity: 0, y: 15 }" :enter="{ opacity: 1, y: 0, transition: { delay: 100 } }" class="card-glass">
    <span class="text-sky-400 font-bold">Etapa 1 — Entorno y Descarga:</span> Preparamos el proyecto en Python y bajamos un video de prueba.
  </div>
  <div v-motion :initial="{ opacity: 0, y: 15 }" :enter="{ opacity: 1, y: 0, transition: { delay: 200 } }" class="card-glass">
    <span class="text-purple-400 font-bold">Etapa 2 — Transcripción Local:</span> Instalamos <code>faster-whisper</code> y vemos cómo extrae el texto con tiempos reales.
  </div>
  <div v-motion :initial="{ opacity: 0, y: 15 }" :enter="{ opacity: 1, y: 0, transition: { delay: 300 } }" class="card-glass">
    <span class="text-emerald-400 font-bold">Etapa 3 — Selección con IA:</span> Configuramos <code>Ollama</code> para que elija los mejores momentos automáticamente.
  </div>
  <div v-motion :initial="{ opacity: 0, y: 15 }" :enter="{ opacity: 1, y: 0, transition: { delay: 400 } }" class="card-glass">
    <span class="text-amber-400 font-bold">Etapa 4 — Render y Prueba Real:</span> Conectamos <code>FFmpeg</code>, generamos los clips verticales y vemos el resultado en pantalla.
  </div>
</div>

<div v-motion :initial="{ opacity: 0, scale: 0.96 }" :enter="{ opacity: 1, scale: 1, transition: { delay: 550 } }" class="mt-6 card-glass border-emerald-500/40 text-center">
  <span class="text-emerald-400 font-bold">Bonus Post-Live:</span> Usaremos este mismo sistema para recortar la grabación de este directo. ¡Manos al código! 💻🐧
</div>