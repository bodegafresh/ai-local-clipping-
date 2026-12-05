---
theme: default
aspectRatio: 16/9
canvasWidth: 980
colorSchema: dark
controls: false
transition: fade-out
highlighter: shiki
lineNumbers: false
title: 'IA local en acción | Clipping 2.0 y próxima misión arcade'
info: 'Segundo directo BodegaFresh Dev · 2 diciembre 2026'
class: cover
---

<div class="eyebrow" v-motion :initial="{opacity:0,y:15}" :enter="{opacity:1,y:0}">BODEGAFRESH DEV / SEGUNDO DIRECTO / OPEN SOURCE</div>
<div class="bigtitle" v-motion :initial="{opacity:0,y:40}" :enter="{opacity:1,y:0,transition:{delay:150}}">DE UN LIVE A UNA<br/><span class="accent">FÁBRICA DE CLIPS.</span></div>
<div class="subtitle" v-motion :initial="{opacity:0}" :enter="{opacity:1,transition:{delay:400}}">Qué construimos · Cómo funciona · Qué viene ahora</div>
<div class="ribbon">FEDORA  ·  PYTHON  ·  OLLAMA  ·  WHISPER  ·  FFMPEG</div>
<div class="footer-sign">@bodegafresh_dev · Código abierto · 2026</div>

<!--
Hola, seguimos la conversación que quedó cortada en el directo anterior. Esta vez no repetiremos la introducción: vamos a abrir el motor de verdad, demostrarlo y conectar con el próximo reto arcade.
-->

<style global>
:root { --brand:#67e8f9; --brand2:#a78bfa; }
.slidev-layout { background: radial-gradient(circle at 80% 7%,#102f4e 0%,#0b1629 32%,#080d18 74%); color:#f4f8ff; padding: 32px 44px; }
.slidev-layout h1 { font-size: 36px !important; line-height:1.13; font-weight:800; letter-spacing:-1.4px; max-width:950px; margin-top:10px; }
.slidev-layout p {color:#bdcbda; font-size:16px; line-height:1.55;}
.eyebrow { color:#67e8f9; text-transform:uppercase; letter-spacing:3px; font-size:12px; font-weight:800; }
.accent {color:#67e8f9;}
.bigtitle {font-size:55px;line-height:1.07;font-weight:900;letter-spacing:-2px;margin-top:44px;}
.subtitle {color:#d7e3f0;font-size:24px;margin-top:22px;line-height:1.4;}
.ribbon { margin-top:28px;color:#a8c4d9;border:1px solid #29475f;display:inline-block;padding:13px 20px;border-radius:30px;font-size:13px;letter-spacing:1.5px; }
.footer-sign {position:absolute;bottom:32px;left:58px;color:#849db3;font-size:13px;}
.panel {background:linear-gradient(145deg,rgba(24,45,69,.82),rgba(14,24,43,.86));border:1px solid #31516e;border-radius:15px;padding:15px; min-height:105px;}
.panel.important {border-color:#39c6de;background:linear-gradient(145deg,rgba(9,74,91,.44),rgba(12,27,46,.9));}
.panel h3 {color:#f3fbff;font-weight:780;font-size:21px;line-height:1.2;margin:5px 0;}
.panel p {font-size:16px;margin-top:7px;}
.kicker {color:#67e8f9;font-size:12px;letter-spacing:1.5px;font-weight:800;}
.metric {background:#12233a;border:1px solid #31516e;border-radius:16px;padding:23px 15px;min-height:220px;}
.metric .n {display:block;font-size:46px;font-weight:900;color:#67e8f9;}
.metric h3 {font-size:23px;font-weight:800;}
.metric p {font-size:15px;}
.pipeline {display:flex;align-items:stretch;justify-content:space-between;gap:7px;}
.pipe {background:#13233a;border:1px solid #4c6680;border-radius:14px;padding:15px 11px;text-align:center;flex:1;min-width:0;min-height:112px;display:flex;flex-direction:column;justify-content:center;gap:7px;}
.pipe b {font-size:16px;color:#67e8f9;}.pipe strong {font-size:15px;letter-spacing:.3px}.pipe small {font-size:12px;color:#aabdd3;}
.arr {color:#67e8f9;align-self:center;font-size:25px;font-weight:700;}
.bottom-note {margin-top:16px;color:#a5b7c9;font-size:15px;border-left:3px solid #67e8f9;padding-left:14px;}
.code-card {background:#07111e;border:1px solid #325270;border-radius:12px;padding:10px 16px;font-family:'DejaVu Sans Mono',monospace;color:#d6efff;white-space:pre-wrap;font-size:15px;line-height:1.45;}
.tag {display:inline-block;padding:7px 12px;margin-top:11px;border:1px solid #2e6e83;color:#76eaf5;border-radius:50px;font-family:monospace;}
.smallpanel {background:#12233b;border:1px solid #31516e;border-radius:13px;padding:22px 13px;min-height:190px;display:flex;flex-direction:column;gap:9px;}
.smallpanel span {font-size:27px;}.smallpanel b {color:#e9f6ff;font-size:20px;}.smallpanel p {font-size:14px;}
.bridge {background:radial-gradient(circle at 70% 45%,#142960,#080d18 67%)!important;}
.slidev-layout .slidev-page-number {color:#6b8196;}

.slidev-layout .mt-12,.slidev-layout .mt-10,.slidev-layout .mt-9,.slidev-layout .mt-8 { margin-top: 24px !important; }
.slidev-layout .mt-7,.slidev-layout .mt-6 { margin-top: 18px !important; }
.slidev-layout .panel p { margin: 5px 0; }
.slidev-layout .pipe strong { overflow-wrap:anywhere; }
.arch-root { text-align:center; background:#132b40; border:1px solid #67e8f9; border-radius:10px; padding:9px; font-size:17px; }
.arch-arrow { text-align:center; color:#67e8f9; line-height:24px; }
.arch-grid { display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:10px; }
.arch-grid > div { background:#13233a; border:1px solid #31516e; border-radius:10px; padding:12px; text-align:center; }
.arch-grid b { display:block; color:#67e8f9; font-size:17px; }
.arch-grid small { display:block; color:#bdcbda; font-size:14px; }
.slidev-layout .mermaid { max-width:100%; min-width:0; }
.slidev-layout .mermaid svg { display:block; max-width:100% !important; max-height:340px !important; width:auto; height:auto; margin:0 auto; }

/* Hide presentation navigation overlays; keyboard navigation remains available. */
.slidev-nav, .slidev-nav-controls, .slidev-nav-menu, .slidev-nav-menu-container,
.slidev-navigation, .slidev-goto, .slidev-goto-dialog, .slidev-slide-selector,
#slidev-nav, #slidev-nav-controls, #slidev-nav-menu, #slidev-goto,
[data-testid="slidev-nav"], [data-testid="slidev-nav-menu"] { display:none !important; }
.slidev-layout { box-sizing:border-box; overflow:hidden; }
.slidev-layout h1 { white-space:normal; overflow-wrap:break-word; }
.slidev-layout .bottom-note { white-space:normal; overflow-wrap:anywhere; max-width:100%; }
.slidev-layout .grid > *, .slidev-layout .panel { min-width:0; overflow-wrap:break-word; }
.slidev-layout .code-card { overflow-wrap:anywhere; }
/* Prevent the Slidev jump-to-slide dialog from overflowing into the live view. */
#slidev-goto-dialog, #slidev-goto-dialog *, .slidev-goto-dialog {
  display: none !important;
  visibility: hidden !important;
  pointer-events: none !important;
}

</style>

---
layout: default
title: 'El directo anterior quedó a medias. El proyecto no.'
---

<div class="eyebrow">01 / LA CONTINUACIÓN</div>

<h1>El directo anterior quedó a medias. <span class="accent">El proyecto no.</span></h1>

<div class="grid grid-cols-2 gap-6 mt-8">
  <div class="panel" v-click><div class="kicker">YA MOSTRAMOS</div><h3>La idea y el porqué</h3><p>Transformar directos largos en clips verticales con herramientas libres, desde Fedora.</p></div>
  <div class="panel important" v-click><div class="kicker">HOY VAMOS A MOSTRAR</div><h3>El motor por dentro</h3><p>Audio, transcripción, criterios editoriales, visión, render, métricas y publicación.</p></div>
</div>
<div class="bottom-note">No es una nueva charla desde cero: es la segunda parte de una construcción real.</div>

<!--
Cuenta en treinta segundos el corte accidental. No más de dos minutos. Cambiar rápidamente a pantalla de terminal.
-->

---
layout: default
title: 'Una transmisión de 90 minutos. Un sistema completo.'
---
<div class="eyebrow">02 / OBJETIVO DE LA SESIÓN</div>

<h1>Una transmisión de 90 minutos. <span class="accent">Un sistema completo.</span></h1>

<div class="grid grid-cols-4 gap-3 mt-9">
  <div class="metric" v-click><span class="n">01</span><h3>Entender</h3><p>Arquitectura y decisiones</p></div>
  <div class="metric" v-click><span class="n">02</span><h3>Demostrar</h3><p>Del video al MP4 vertical</p></div>
  <div class="metric" v-click><span class="n">03</span><h3>Evaluar</h3><p>Calidad y costo real</p></div>
  <div class="metric" v-click><span class="n">04</span><h3>Conectar</h3><p>Del clipping al gaming</p></div>
</div>
<div class="bottom-note">Promesa responsable: mostramos capacidades verificadas en el código; validamos la calidad en directo.</div>

---
layout: default
title: 'Del material original al clip publicable'
---
<div class="eyebrow">03 / MAPA DEL SISTEMA</div>

<h1>Del material original al <span class="accent">clip publicable</span></h1>

<div class="pipeline mt-10">
 <div class="pipe" v-click><b>01</b><strong>INGESTA</strong><small>URL / OBS</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>02</b><strong>AUDIO</strong><small>FFmpeg / adaptación</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>03</b><strong>TEXTO</strong><small>Whisper + señales</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>04</b><strong>CRITERIO</strong><small>Ollama + visión</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>05</b><strong>RENDER</strong><small>FFmpeg / 9:16</small></div>
</div>
<div class="mt-12 panel"><span class="accent">SALIDAS</span> · MP4 · subtítulos SRT · metadatos JSON · copy de publicación · referencia al video original</div>

<!--
Este es el diagrama ancla. Recomiendo mantenerlo visible mientras abres README y CLI. Cada caja corresponde a un módulo real del repositorio.
-->

---
layout: default
title: 'Módulos del pipeline y sus responsabilidades'
---
<div class="eyebrow">03B / ARQUITECTURA INTERNA</div>

<h1>Módulos del pipeline <span class="accent">y sus responsabilidades</span></h1>

<div class="arch-root" v-click><b>cli.py</b> · Orquestación y configuración</div>
<div class="arch-arrow">↓</div>
<div class="arch-grid">
<div v-click><b>media.py</b><small>Ingesta, audio y render</small></div>
<div v-click><b>transcribe.py</b><small>Whisper y timestamps</small></div>
<div v-click><b>audio_enrich.py</b><small>Señales acústicas</small></div>
<div v-click><b>ollama.py</b><small>Selección editorial</small></div>
<div v-click><b>vision.py</b><small>Validación visual</small></div>
<div v-click><b>framing.py</b><small>Encuadre del hablante</small></div>
</div>
<div class="arch-arrow">↓</div>
<div class="arch-root" v-click><b>schema.py</b> · Contratos, normalización y metadatos</div>

<!-- Mapa de responsabilidades, no grafo exacto de imports. -->

---
layout: default
title: 'El audio decide lo que entiende la IA'
---
<div class="eyebrow">04 / INGESTA + SONIDO</div>

<h1>El audio decide <span class="accent">lo que entiende la IA</span></h1>

<div class="grid grid-cols-2 gap-6 mt-7">
 <div class="panel" v-click><div class="kicker">FUENTE LIMPIA · ESTUDIO</div><h3>Conservar la voz natural</h3><p>Filtrado ligero y normalización sin destruir el timbre.</p><div class="tag">--audio-mode studio</div></div>
 <div class="panel" v-click><div class="kicker">FUENTE RUIDOSA</div><h3>Mejorar inteligibilidad</h3><p>Reducción de ruido y aislamiento opcional; revisión auditiva obligatoria.</p><div class="tag">--audio-mode noisy</div></div>
</div>
<div class="bottom-note">Cuidado: separar voces no siempre mejora una grabación. En gaming puede destruir música y efectos.</div>

---
layout: default
title: 'Whisper escucha las palabras. El contexto cuenta la historia.'
---
<div class="eyebrow">05 / TRANSCRIPCIÓN + CONTEXTO</div>

<h1>Whisper escucha las palabras. <span class="accent">El contexto cuenta la historia.</span></h1>

<div class="grid grid-cols-2 gap-7 mt-8">
  <div class="panel" v-click><div class="kicker">CAPA TRANSCRIPCIÓN</div><h3>faster-whisper</h3><p>Español · marcas de tiempo por palabra · VAD · procesamiento local.</p></div>
  <div class="panel" v-click><div class="kicker">CAPA ACÚSTICA</div><h3>audio_enrich.py</h3><p>Señales de pausa, énfasis y posible reacción para enriquecer candidatos.</p></div>
</div>
<div class="code-card mt-7" v-click>[00:41.2] «Pensé que era fácil…»<br/><span class="accent">[PAUSA 1.8s] [ÉNFASIS ALTO]</span></div>
<div class="bottom-note">Una subida de volumen no demuestra una risa: son pistas, no certezas.</div>

---
layout: default
title: 'El mejor clip depende de qué quieres lograr'
---
<div class="eyebrow">06 / DECISIÓN EDITORIAL</div>

<h1>El mejor clip depende de <span class="accent">qué quieres lograr</span></h1>

<div class="grid grid-cols-4 gap-3 mt-9">
 <div class="smallpanel" v-click><span>😂</span><b>HUMOR</b><p>Premisa, giro y remate</p></div>
 <div class="smallpanel" v-click><span>🎓</span><b>EDUCAR</b><p>Problema y solución</p></div>
 <div class="smallpanel" v-click><span>📣</span><b>VENDER</b><p>Dolor, prueba, CTA</p></div>
 <div class="smallpanel" v-click><span>🎮</span><b>GAMING</b><p>Tensión, clímax, reacción</p></div>
</div>
<div class="mt-7 panel" v-click>También: <b>auto · noticias · debate</b> — perfiles configurables desde <code>--style</code></div>

---
layout: default
title: 'El modelo propone. La visión contrasta.'
---
<div class="eyebrow">07 / OLLAMA + VISIÓN</div>

<h1>El modelo propone. <span class="accent">La visión contrasta.</span></h1>

<div class="pipeline mt-10">
 <div class="pipe" v-click><b>A</b><strong>TRANSCRIPCIÓN</strong><small>Texto y contexto</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>B</b><strong>CANDIDATOS</strong><small>Ollama / JSON</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>C</b><strong>KEYFRAMES</strong><small>4 imágenes</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>D</b><strong>RANKING</strong><small>Calidad editorial</small></div>
</div>
<div class="grid grid-cols-2 gap-4 mt-9">
<div class="panel"><b>Visión opcional</b><p>Actividad visual, diagramas, cámara, composición.</p></div>
<div class="panel"><b>Fallback</b><p>Si el modelo visual falla, el motor puede continuar sin él.</p></div>
</div>

---
layout: default
title: 'Un clip es una pequeña producción audiovisual'
---
<div class="eyebrow">08 / RESULTADO VISIBLE</div>

<h1>Un clip es <span class="accent">una pequeña producción audiovisual</span></h1>

<div class="grid grid-cols-3 gap-4 mt-8">
 <div class="panel" v-click><h3>Composición</h3><p>9:16 · rostro o encuadre completo · cámara y diagramas cuando corresponde.</p></div>
 <div class="panel" v-click><h3>Retención</h3><p>Gancho inicial · subtítulos animados · microzoom · progreso y SFX propios.</p></div>
 <div class="panel" v-click><h3>Publicación</h3><p>Título · copy · hashtags · video original con timestamp.</p></div>
</div>
<div class="bottom-note">La accesibilidad y la legibilidad importan más que agregar efectos a cada segundo.</div>

---
layout: default
title: 'Lo que aprendimos probando resultados reales'
---
<div class="eyebrow">09 / CALIDAD > EFECTOS</div>

<h1>Lo que aprendimos <span class="accent">probando resultados reales</span></h1>

<div class="grid grid-cols-2 gap-5 mt-7">
 <div class="panel" v-click><div class="kicker">ANTES · PROBLEMA</div><h3>Audio metálico o bajo</h3><p>Procesamiento agresivo sobre fuentes que ya eran buenas.</p></div>
 <div class="panel important" v-click><div class="kicker">AHORA · CRITERIO</div><h3>Audio adaptable</h3><p>Seleccionar tratamiento y contrastar con el original.</p></div>
 <div class="panel" v-click><div class="kicker">ANTES · PROBLEMA</div><h3>Diagramas ilegibles</h3><p>Zoom centrado y recortes laterales en formato vertical.</p></div>
 <div class="panel important" v-click><div class="kicker">AHORA · CRITERIO</div><h3>Pan & Scan guiado</h3><p>Vista general, recorrido y cierre completo.</p></div>
</div>

---
layout: default
title: 'Cuatro comandos. Un caso real.'
---
<div class="eyebrow">10 / DEMO EN TERMINAL</div>

<h1>Cuatro comandos. <span class="accent">Un caso real.</span></h1>

<div class="code-card mt-6" v-click>ollama list<br/>python3 -m clipper --help</div>
<div class="code-card mt-4" v-click>clips grabacion_obs.mp4 --render-dir clips_demo \<br/>--style educar --vision --audio-mode studio \<br/>--diagram-zoom auto --split-webcam auto</div>
<div class="code-card mt-4" v-click>python3 -m unittest discover -s tests -v</div>
<div class="bottom-note">Para grabaciones largas, usar transcripción cacheada reduce la espera y facilita una demo estable.</div>

<!--
En este punto sal de las diapositivas, abre la terminal, enseña ayuda, README, la ejecución y un clip final. Prepara material de respaldo si el modelo no responde.
-->

---
layout: default
title: 'Un modelo para cada tarea. No todo tiene que ser grande.'
---
<div class="eyebrow">11 / MODELOS LOCALES</div>

<h1>Un modelo para cada tarea. <span class="accent">No todo tiene que ser grande.</span></h1>

<div class="grid grid-cols-3 gap-4 mt-8">
 <div class="panel" v-click><div class="kicker">RÁPIDO · TEXTO</div><h3>qwen2.5:7b</h3><p>Baseline compatible con la configuración actual del CLI.</p></div>
 <div class="panel" v-click><div class="kicker">MULTIMODAL ACTUAL</div><h3>qwen3-vl:8b</h3><p>Visión identificada por el detector actual del proyecto.</p></div>
 <div class="panel important" v-click><div class="kicker">PRÓXIMO EXPERIMENTO</div><h3>qwen3.5:9b</h3><p>Modelo multimodal moderno; requiere validar integración de autodetección y memoria.</p></div>
</div>
<div class="bottom-note">Ollama no hace el trabajo de FFmpeg ni sustituye Whisper: usamos especialistas en cada etapa.</div>

---
layout: default
title: 'Gratis por minuto de API ≠ costo cero'
---
<div class="eyebrow">12 / VELOCIDAD Y COSTOS</div>

<h1>Gratis por minuto de API <span class="accent">≠ costo cero</span></h1>

<div class="grid grid-cols-2 gap-7 mt-8">
 <div class="panel" v-click><h3>Qué medimos</h3><p>Tiempo de audio, Whisper, Ollama, visión, render y total.</p><p>Comparación con y sin visión y efectos.</p></div>
 <div class="panel" v-click><h3>Qué cuesta</h3><p>Electricidad, hardware, almacenamiento, mantenimiento y tiempo de revisión.</p><p>La publicación es manual hasta automatizarla y comprobar reglas de cada plataforma.</p></div>
</div>
<div class="bottom-note">No prometer «procesar 90 min en 3 min»: mostrar los tiempos medidos en esta máquina.</div>

---
layout: default
title: 'Un directo semanal. Clips que siguen trabajando.'
---
<div class="eyebrow">13 / CRECIMIENTO SOSTENIBLE</div>

<h1>Un directo semanal. <span class="accent">Clips que siguen trabajando.</span></h1>

<div class="grid grid-cols-3 gap-4 mt-8">
 <div class="panel" v-click><h3>Descubrimiento</h3><p>Shorts · Reels · TikTok. Cada pieza tiene una idea completa.</p></div>
 <div class="panel" v-click><h3>Autoridad</h3><p>YouTube largo + GitHub: demostración y código verificable.</p></div>
 <div class="panel" v-click><h3>Negocio</h3><p>Consultoría y automatización: interés cualificado, no solo visualizaciones.</p></div>
</div>
<div class="bottom-note">Métricas: retención, tiempo de visualización, guardados, clics al perfil y consultas reales.</div>

---
layout: default
title: 'La automatización no elimina el criterio humano'
---
<div class="eyebrow">14 / LIMITACIONES Y PRÓXIMAS MEJORAS</div>

<h1>La automatización no elimina el <span class="accent">criterio humano</span></h1>

<div class="grid grid-cols-2 gap-4 mt-7">
 <div class="panel" v-click><h3>Transcripción</h3><p>Acento chileno, nombres técnicos, muletillas, subtítulos demasiado rápidos.</p></div>
 <div class="panel" v-click><h3>Selección</h3><p>Falsos positivos de humor, ironía y detección de reacciones.</p></div>
 <div class="panel" v-click><h3>Producción</h3><p>Balance voz/ambiente, calidad de diagramas, errores de encuadre.</p></div>
 <div class="panel" v-click><h3>Rendimiento</h3><p>Benchmark real, fallback GPU/CPU y límites de VRAM.</p></div>
</div>
<div class="bottom-note">Próximo ciclo de ingeniería: corpus de prueba, evaluación de calidad y benchmarks reproducibles.</div>

---
layout: center
class: bridge
title: 'Próxima misión arcade'
---
<div class="eyebrow">15 / CAMBIO DE UNIVERSO</div>
<div class="bigtitle">LA PRÓXIMA SEMANA…<br/><span class="accent">SE VIENE EL ARCADE.</span></div>
<div class="subtitle">Del pipeline inteligente a la diversión con ingeniería real.</div>
<div class="ribbon">KILLER INSTINCT · MIDWAY ULTRA 64 · FEDORA · MAME</div>

<!--
Cambio de ritmo. Enseña una captura legal de tu propia sesión de MAME; no uses música comercial como cortina si no tienes derechos.
-->

---
layout: default
title: 'Killer Instinct en Fedora a la mejor calidad posible'
---
<div class="eyebrow">16 / MISIÓN ARCADE · FASE UNO</div>

<h1>Killer Instinct en Fedora <span class="accent">a la mejor calidad posible</span></h1>

<div class="grid grid-cols-3 gap-4 mt-8">
 <div class="panel" v-click><h3>Emulación fiable</h3><p>MAME, ROM/CHD propios, comprobación de velocidad y audio estable.</p></div>
 <div class="panel" v-click><h3>Imagen</h3><p>BGFX + Vulkan, escalado 1080p, comparar CRT vs bordes nítidos.</p></div>
 <div class="panel" v-click><h3>Control</h3><p>Respuesta al mando, latencia y fluidez; perfiles medibles, no promesas.</p></div>
</div>
<div class="bottom-note">1080p es resolución de salida: no significa gráficos nativos 1080p en un juego arcade clásico.</div>

---
layout: default
title: 'Crear un joystick remoto de verdad'
---
<div class="eyebrow">17 / MISIÓN ARCADE · FASE DOS</div>

<h1>Crear un <span class="accent">joystick remoto</span> de verdad</h1>

<div class="pipeline mt-12">
 <div class="pipe" v-click><b>01</b><strong>INVITADO</strong><small>Web / SDL</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>02</b><strong>MENSAJE</strong><small>Protobuf</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>03</b><strong>SERVIDOR</strong><small>C++ WebSocket</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>04</b><strong>UINPUT</strong><small>Dispositivo virtual</small></div><span class="arr">→</span>
 <div class="pipe" v-click><b>05</b><strong>MAME</strong><small>Combate</small></div>
</div>
<div class="mt-9 panel"><b>Requisitos para jugar online:</b> autenticación, dueño único del control, timeout con estado neutro, límites de mensajes, medición de RTT/jitter y canal de video aparte.</div>
<div class="bottom-note">Meta de prototipo, no función actualmente implementada en ai-local-clipping.</div>

---
layout: default
title: 'Dos sesiones. Una historia que continúa.'
---
<div class="eyebrow">18 / RUTA DE INGENIERÍA</div>

<h1>Dos sesiones. <span class="accent">Una historia que continúa.</span></h1>

<div class="grid grid-cols-3 gap-5 mt-9">
 <div class="panel" v-click><div class="kicker">HOY</div><h3>Clipping 2.0</h3><p>IA local, calidad, resultados y estrategia de contenidos.</p></div>
 <div class="panel" v-click><div class="kicker">PRÓXIMO DIRECTO</div><h3>Killer Instinct</h3><p>MAME/BGFX, ajustes visuales, mando local, prueba reproducible.</p></div>
 <div class="panel" v-click><div class="kicker">DESPUÉS</div><h3>Arcade online</h3><p>WebSocket C++ + Protobuf + uinput + juego remoto de baja latencia.</p></div>
</div>
<div class="bottom-note">Cada directo se convierte en nuevo material para nuestro propio motor de clipping.</div>

---
layout: center
class: cover
title: 'Cierre y comunidad'
---
<div class="eyebrow">19 / CIERRE + COMUNIDAD</div>
<div class="bigtitle">EL CÓDIGO SE COMPARTE.<br/><span class="accent">EL APRENDIZAJE TAMBIÉN.</span></div>
<div class="subtitle">¿Qué parte del pipeline te gustaría que midamos o mejoremos?</div>
<div class="ribbon">github.com/bodegafresh/ai-local-clipping-</div>
<div class="footer-sign">@bodegafresh_dev · Sígueme para la próxima misión arcade</div>

<!--
Cierre con pregunta concreta. Si queda tiempo, enseñar una muestra de clip de hoy y explicar cómo se transformará en las publicaciones de la semana.
-->

---
layout: end
title: 'Gracias por acompañar esta construcción.'
---

<h1>Gracias por acompañar esta construcción.</h1>

**Nos vemos en el arcade.**


