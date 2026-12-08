---
theme: default
aspectRatio: 16/9
canvasWidth: 980
colorSchema: dark
controls: false
transition: fade-out
highlighter: shiki
lineNumbers: false
title: 'Agentes de IA, Rust y tecnología aplicada'
info: 'BodegaFresh Dev · Episodio 03 · Ruta de migración real'
class: cover
---

<div class="eyebrow" v-motion :initial="{opacity:0,y:18}" :enter="{opacity:1,y:0}">BODEGAFRESH DEV / EPISODIO 03 / INGENIERÍA EN VIVO</div>
<div class="hero" v-motion :initial="{opacity:0,y:35}" :enter="{opacity:1,y:0,transition:{delay:140,duration:650}}">IA QUE ACTÚA.<br/><span class="rust">CÓDIGO QUE RESPONDE.</span></div>
<div class="hero-sub" v-motion :initial="{opacity:0}" :enter="{opacity:1,transition:{delay:430}}">Agentes, software libre y Rust: del laboratorio a problemas reales.<br/>Caso práctico: nuestra fábrica de clips.</div>
<div class="chips"><span>FEDORA</span><span>RUST</span><span>WHISPER</span><span>OLLAMA</span><span>FFMPEG</span></div>
<div class="footer-sign">@bodegafresh_dev · github.com/bodegafresh/ai-local-clipping-</div>

<!--
GANCHO (20–30 s): "Ya construimos un sistema que transforma mis directos en clips para TikTok. Hoy voy a cuestionar una decisión: ¿y si el motor estuviera escrito en Rust? No voy a prometer que será más rápido. Lo vamos a comprobar." 
No afirmar que Rust reemplaza modelos IA o FFmpeg.
-->

<style global>
:root{--mint:#67e8f9;--orange:#fb923c;--violet:#c4b5fd}
*{box-sizing:border-box}
.slidev-layout{background:radial-gradient(circle at 82% 12%,rgba(42,80,116,.48),transparent 40%),radial-gradient(circle at 8% 95%,rgba(100,60,35,.21),transparent 38%),#080e1a;color:#eff8ff;padding:31px 47px;overflow:hidden}
.slidev-layout::after{content:"";position:absolute;right:-120px;bottom:-185px;width:420px;height:420px;border:1px solid rgba(251,146,60,.08);border-radius:50%;pointer-events:none}
.slidev-layout h1{font-weight:850;letter-spacing:-1.4px;line-height:1.13;font-size:35px!important;margin:7px 0 11px;max-width:900px}
.slidev-layout p{color:#c0d1e0;font-size:16px;line-height:1.38}
.eyebrow{font-size:12px;color:#67e8f9;font-weight:850;letter-spacing:2.2px;text-transform:uppercase}
.accent{color:#67e8f9}.rust{color:#fb923c}.python{color:#67e8f9}.violet{color:#c4b5fd}
.hero{font-size:65px;font-weight:950;letter-spacing:-4px;line-height:1.06;margin-top:39px}
.hero-sub{font-size:24px;color:#d5e4f0;line-height:1.4;margin-top:20px}
.chips{display:flex;gap:9px;margin-top:24px;flex-wrap:wrap}
.chips span,.pill{display:inline-block;border:1px solid #355772;border-radius:25px;color:#a5c6d9;background:#112339;padding:7px 12px;font-size:12px;letter-spacing:.6px}
.footer-sign{position:absolute;bottom:20px;left:48px;color:#7894ab;font-size:12px}
.panel{background:linear-gradient(142deg,rgba(23,44,66,.96),rgba(11,23,41,.93));border:1px solid #355471;border-radius:14px;padding:16px;min-width:0}
.panel.hot{border-color:rgba(251,146,60,.8);background:linear-gradient(145deg,#322419,#13253a)}
.panel.mint{border-color:#318ea5}
.panel b,.panel h3{display:block;color:#f1f9ff;font-size:19px;margin:2px 0 7px}
.panel p{font-size:15px;margin:4px 0}
.panel small{display:block;color:#94b1c7;font-size:12px;line-height:1.45}
.kicker{color:#67e8f9;font-size:12px;font-weight:850;letter-spacing:1.4px;margin-bottom:5px}
.kicker.orange{color:#fb923c}
.note{border-left:3px solid #67e8f9;padding:8px 13px;color:#a9c5d6;font-size:15px;margin-top:15px;background:rgba(18,39,57,.28);max-width:95%}
.codebox{background:#06121d;border:1px solid #28516d;border-radius:13px;padding:16px 19px;color:#d6f6ff;font:15px/1.6 'DejaVu Sans Mono',monospace;white-space:pre-wrap;overflow-wrap:anywhere}
.flow{display:flex;gap:8px;align-items:stretch;margin-top:26px}
.flow .step{flex:1;min-width:0;min-height:117px;border:1px solid #355471;border-radius:13px;background:#102338;padding:16px 9px;display:flex;align-items:center;justify-content:center;flex-direction:column;text-align:center}
.flow .step em{font-style:normal;color:#67e8f9;font-weight:850;font-size:13px}
.flow .step strong{font-size:16px;margin-top:7px;line-height:1.17}
.flow .step small{font-size:12px;color:#afc7d8;margin-top:6px}
.flow .arrow{align-self:center;font-size:24px;color:#67e8f9}
.legend{font-size:12px;color:#9ab8ca;margin-top:13px}
.mini{font-size:13px!important}
.mono{font-family:monospace}
.num{font-size:39px;font-weight:900;color:#67e8f9;line-height:1.2}
.vs{font-weight:950;font-size:38px;color:#fb923c;line-height:1.2}
.two{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin-top:18px}
.three{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:13px;margin-top:18px}
.four{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin-top:20px}
.table-lite{width:100%;border-collapse:collapse;margin-top:14px;font-size:15px}
.table-lite th{text-align:left;color:#67e8f9;font-size:13px;border-bottom:1px solid #4d708b;padding:9px}
.table-lite td{color:#d4e3ef;padding:10px 9px;border-bottom:1px solid #243e56;vertical-align:top}
.table-lite td:first-child{color:#f6fbff;font-weight:750}
.callout{background:#10344a;border:1px solid #3c91a3;border-radius:15px;padding:15px 20px;margin-top:18px;color:#e8faff}
.slidev-layout pre{font-size:13px!important}
.slidev-layout .slidev-page-number{color:#738ca5}
@media (prefers-reduced-motion:reduce){.slidev-layout *{animation:none!important;transition:none!important}}
</style>


---
layout: default
title: "Un directo, varias rutas posibles"
---

<div class="eyebrow">MAPA / 90–120 MIN</div>

# Un directo, varias rutas posibles

<div class="two">
<div class="panel " v-click><div class="kicker">10–15 MIN</div><b>Entender</b><p>Qué es un agente y por qué importa.</p></div>
<div class="panel hot" v-click><div class="kicker">15–25 MIN</div><b>Contrastar</b><p>Rust, Python y evidencia científica.</p></div>
<div class="panel " v-click><div class="kicker">40–60 MIN</div><b>Experimentar</b><p>Configurar, probar, corregir y medir.</p></div>
<div class="panel " v-click><div class="kicker">15–20 MIN</div><b>Conectar y cerrar</b><p>Aplicaciones cotidianas, preguntas y resultados.</p></div>
</div><div class="note">Reserva los últimos 10 minutos. Si la instalación consume tiempo, cambia a la demo preparada. No hay obligación de cubrir todo.</div>

<!--
Los tiempos son ventanas orientativas; recortar teoría o ramas según avance.
-->

---
layout: default
title: "Un chatbot no es necesariamente un agente"
---

<div class="eyebrow">FUNDAMENTOS</div>

# Un chatbot no es necesariamente un agente

<div class="two">
<div class="panel " v-click><div class="kicker">CHAT</div><b>Responde</b><p>El usuario ejecuta las acciones.</p></div>
<div class="panel hot" v-click><div class="kicker">AGENTE</div><b>Actúa y observa</b><p>Usa herramientas, modifica estado y recibe feedback.</p></div>
<div class="panel " v-click><div class="kicker">WORKFLOW</div><b>Secuencia definida</b><p>El programa controla los pasos y las reglas.</p></div>
<div class="panel " v-click><div class="kicker">AUTONOMÍA</div><b>Decisiones acotadas</b><p>El agente elige pasos dentro de permisos y presupuesto.</p></div>
</div>

<!--
Ejemplo cotidiano: clasificar gastos versus ejecutar pagos. No delegar pagos.
-->

---
layout: default
title: "El modelo no es todo el sistema"
---

<div class="eyebrow">ARQUITECTURA AGÉNTICA</div>

# El modelo no es todo el sistema

<div class="two">
<div class="panel " v-click><div class="kicker">MODELO</div><b>LLM local o remoto</b><p>Propone acciones; puede equivocarse.</p></div>
<div class="panel hot" v-click><div class="kicker">HARNESS</div><b>Orquestador</b><p>Contexto, herramientas, límites, estado y recuperación.</p></div>
<div class="panel " v-click><div class="kicker">ENTORNO</div><b>Herramientas</b><p>Git, archivos, terminal, pruebas, APIs.</p></div>
<div class="panel " v-click><div class="kicker">CONTROL</div><b>Políticas y evaluación</b><p>Permisos mínimos, aprobación y evidencia.</p></div>
</div><div class="note">MCP conecta herramientas y contexto; A2A facilita comunicación entre agentes. Ninguno garantiza seguridad.</div>

<!--
Fuente: survey Wang et al., 2026, taxonomía y protocolos.
-->

---
layout: default
title: "Cinco dimensiones para entender un agente"
---

<div class="eyebrow">PAPER / SURVEY 2026</div>

# Cinco dimensiones para entender un agente

<div class="two">
<div class="panel " v-click><div class="kicker">INTERACCIÓN</div><b>Cómo se solicita</b><p>Completado, conversación o tarea de varios pasos.</p></div>
<div class="panel hot" v-click><div class="kicker">ARQUITECTURA</div><b>Cómo computa</b><p>Modelo y componentes que lo rodean.</p></div>
<div class="panel " v-click><div class="kicker">DESPLIEGUE</div><b>Dónde funciona</b><p>Local, remoto o integrado.</p></div>
<div class="panel " v-click><div class="kicker">ORQUESTACIÓN + SUPERVISIÓN</div><b>Quién coordina y aprueba</b><p>Separar número de agentes de control humano.</p></div>
</div><div class="note">Wang et al., DOI 10.1007/s41019-026-00371-9, pp. 1–3. Revisión de alcance; corte febrero 2026.</div>

<!--
La revisión no es exhaustiva. No equiparar popularidad con madurez.
-->

---
layout: default
title: 'El experimento: aprender sin romper'
---

<div class="eyebrow">01 / LA PREGUNTA</div>
# ¿Reescribir por moda… o <span class="accent">migrar con criterio?</span>

<div class="two">
  <div class="panel mint" v-click><div class="kicker">LO QUE YA TENEMOS</div><h3>Una fábrica de clips en Python</h3><p>Recibe videos, transcribe, selecciona momentos con IA y produce clips verticales publicables.</p></div>
  <div class="panel hot" v-click><div class="kicker orange">LA HIPÓTESIS</div><h3>Rust puede mejorar el núcleo operativo</h3><p>Tipos, errores explícitos, concurrencia y distribución de binarios. ¿Cuánto vale el cambio?</p></div>
</div>
<div class="callout" v-click><b>Regla del directo:</b> el objetivo no es ganar una guerra de lenguajes. Es aprender Rust y conservar resultados útiles.</div>

<!--
Pregunta al chat: ¿qué migrarían primero? Invita a comentar antes de dar respuesta.
-->

---
layout: default
title: 'El sistema real que estamos migrando'
---

<div class="eyebrow">02 / ESTADO ACTUAL</div>
# Antes de tocar código: <span class="accent">conocer el sistema</span>

<div class="flow">
  <div class="step" v-click><em>01</em><strong>VIDEO</strong><small>local / yt-dlp</small></div><span class="arrow">→</span>
  <div class="step" v-click><em>02</em><strong>AUDIO</strong><small>FFmpeg / limpieza</small></div><span class="arrow">→</span>
  <div class="step" v-click><em>03</em><strong>TEXTO</strong><small>Whisper</small></div><span class="arrow">→</span>
  <div class="step" v-click><em>04</em><strong>IA</strong><small>Ollama + visión</small></div><span class="arrow">→</span>
  <div class="step" v-click><em>05</em><strong>CLIPS</strong><small>FFmpeg + JSON</small></div>
</div>

<div class="note">El proyecto conserva además modos de audio, subtítulos, encuadre, efectos, metadatos y pruebas. Esto no es un “hola mundo”.</div>

<!--
Abrir README y mostrar módulos reales de clipper en GitHub o local.
-->

---
layout: default
title: 'Dos formas de usar IA'
---
<div class="eyebrow">07A / EL CAMBIO DE PARADIGMA</div>

# IA dentro del producto <span class="rust">vs.</span> IA construyendo el producto

<div class="two">
<div class="panel" v-click><div class="kicker">IA EN EJECUCIÓN</div><h3>Whisper + Ollama</h3><p>Transcriben y seleccionan clips. Son parte del producto.</p></div>
<div class="panel hot" v-click><div class="kicker orange">IA EN DESARROLLO</div><h3>OpenCode / Codex</h3><p>Leen el repositorio, proponen cambios, ejecutan herramientas y corrigen código.</p></div>
</div>
<div class="callout">Hipótesis: un lenguaje con restricciones verificables puede mejorar el ciclo de trabajo del agente.</div>

---
layout: default
title: "¿Cómo sabemos si un agente resolvió algo?"
---

<div class="eyebrow">PAPER / SWE-BENCH</div>

# ¿Cómo sabemos si un agente resolvió algo?

<div class="two">
<div class="panel " v-click><div class="kicker">2.294</div><b>Problemas reales</b><p>12 repositorios Python; issues y PR históricos.</p></div>
<div class="panel hot" v-click><div class="kicker">FAIL → PASS</div><b>Evidencia ejecutable</b><p>El parche debe pasar pruebas asociadas y regresiones.</p></div>
<div class="panel " v-click><div class="kicker">1,96 %</div><b>Resultado histórico</b><p>Claude 2 con BM25 en la evaluación original.</p></div>
<div class="panel " v-click><div class="kicker">LÍMITE</div><b>No es un ranking actual</b><p>No mide todas las tareas ni compara Rust con Python.</p></div>
</div><div class="note">Jimenez et al., ICLR 2024, arXiv:2310.06770, pp. 1–3.</div>

<!--

-->

---
layout: default
title: "La interfaz del agente cambia el resultado"
---

<div class="eyebrow">PAPER / SWE-AGENT</div>

# La interfaz del agente cambia el resultado

<div class="two">
<div class="panel " v-click><div class="kicker">12,47 %</div><b>SWE-agent</b><p>GPT-4 Turbo sobre 2.294 tareas.</p></div>
<div class="panel hot" v-click><div class="kicker">3,8 %</div><b>Referencia histórica</b><p>Sistema no interactivo con recuperación.</p></div>
<div class="panel " v-click><div class="kicker">ACI</div><b>Herramientas diseñadas para agentes</b><p>Acciones simples, compactas y feedback conciso.</p></div>
<div class="panel " v-click><div class="kicker">GUARDRAILS</div><b>Evitar errores acumulados</b><p>Validar ediciones y facilitar recuperación.</p></div>
</div><div class="note">Yang et al., NeurIPS 2024, arXiv:2405.15793, pp. 1–3. En Lite: +10,7 puntos frente a shell base.</div>

<!--
No atribuir todo el contraste histórico exclusivamente a la interfaz; la ablación Lite es más específica.
-->

---
layout: default
title: "Rust también desafía a los agentes"
---

<div class="eyebrow">PAPER / RUST-SWE-BENCH</div>

# Rust también desafía a los agentes

<div class="two">
<div class="panel " v-click><div class="kicker">500 / 34</div><b>Tareas / repositorios</b><p>Benchmark de problemas reales en Rust.</p></div>
<div class="panel hot" v-click><div class="kicker">21,2 % → 28,6 %</div><b>Mejor baseline → RustForger</b><p>+7,4 puntos; +34,9 % relativo.</p></div>
<div class="panel " v-click><div class="kicker">DIFICULTADES</div><b>Tipos, traits y contexto</b><p>Reproducir el problema es decisivo.</p></div>
<div class="panel " v-click><div class="kicker">RUSTFORGER</div><b>Entorno y trazado</b><p>Aislamiento de pruebas y trazado dinámico.</p></div>
</div><div class="note">Xiang et al., ICSE 2026, arXiv:2602.22764, pp. 1–2. No comparar directamente con SWE-bench Python.</div>

<!--

-->

---
layout: default
title: "Un contraejemplo: migrar de Rust a Python"
---

<div class="eyebrow">PAPER / PREPRINT ABRIL 2026</div>

# Un contraejemplo: migrar de Rust a Python

<div class="two">
<div class="panel " v-click><div class="kicker">SWE-BENCH VERIFIED</div><b>73,8 % Python / 70 % Rust</b><p>59/80 frente a 56/80 en el subconjunto estudiado.</p></div>
<div class="panel hot" v-click><div class="kicker">TERMINAL-BENCH</div><b>42,5 % Python / 47,5 % Rust</b><p>Resultado de la repetición completa tras correcciones.</p></div>
<div class="panel " v-click><div class="kicker">648K → 41K LOC</div><b>Tamaño reportado</b><p>Port de Codex CLI estudiado por los autores.</p></div>
<div class="panel " v-click><div class="kicker">LECCIÓN</div><b>La latencia importa</b><p>Si domina la API del modelo, cambiar lenguaje puede aportar poco.</p></div>
</div><div class="note">Wang y Sengupta, arXiv:2604.11518v1, pp. 1–2. Preprint de un port, no anuncio de migración oficial de Codex.</div>

<!--

-->

---
layout: default
title: "Productividad: medir antes de prometer"
---

<div class="eyebrow">CONTINGENCIA / EVIDENCIA</div>

# Productividad: medir antes de prometer

<div class="two">
<div class="panel " v-click><div class="kicker">VELOCIDAD</div><b>Generar no es entregar</b><p>Medir revisión, correcciones y tiempo total.</p></div>
<div class="panel hot" v-click><div class="kicker">19 %</div><b>Un resultado adverso</b><p>El survey cita un ensayo METR con desarrolladores experimentados en tareas familiares.</p></div>
<div class="panel " v-click><div class="kicker">VIBE CODING</div><b>Explorar rápidamente</b><p>Útil para prototipos; no sustituye criterios de aceptación.</p></div>
<div class="panel " v-click><div class="kicker">SPEC + TESTS</div><b>Ingeniería asistida</b><p>Contrato, pruebas independientes y revisión humana.</p></div>
</div><div class="note">Survey 2026, p. 2. El 19 % no se generaliza a todos los modelos, personas o tareas.</div>

<!--

-->

---
layout: default
title: "Rust y agentes: herramientas en evolución"
---

<div class="eyebrow">CONTINGENCIA / ECOSISTEMA</div>

# Rust y agentes: herramientas en evolución

<div class="two">
<div class="panel " v-click><div class="kicker">SYMPOSIUM</div><b>Contexto especializado</b><p>Explorar documentación oficial y compatibilidad instalada.</p></div>
<div class="panel hot" v-click><div class="kicker">CARGO</div><b>Feedback estructurado</b><p>Diagnósticos JSON, pruebas y lint.</p></div>
<div class="panel " v-click><div class="kicker">MCP</div><b>Herramientas externas</b><p>Conectar capacidades con permisos explícitos.</p></div>
<div class="panel " v-click><div class="kicker">LOCAL</div><b>Ollama + OpenCode</b><p>Comprobar soporte de herramientas antes de automatizar.</p></div>
</div><div class="note">Referencias oficiales en FUENTES.md. No se verificaron versiones actuales en esta entrega.</div>

<!--

-->

---
layout: default
title: 'El compilador como feedback del agente'
---
<div class="eyebrow">07B / AGENTIC ENGINEERING</div>

# El agente propone. <span class="rust">El compilador responde.</span>

<div class="flow">
<div class="step" v-click><em>01</em><strong>SPEC</strong><small>Contrato y pruebas</small></div><span class="arrow">→</span>
<div class="step" v-click><em>02</em><strong>AGENTE</strong><small>Genera cambios</small></div><span class="arrow">→</span>
<div class="step" v-click><em>03</em><strong>CARGO</strong><small>Diagnósticos JSON</small></div><span class="arrow">→</span>
<div class="step" v-click><em>04</em><strong>REVISIÓN</strong><small>Tests + humano</small></div>
</div>
<div class="callout" v-click>↶ Si falla: devolver diagnóstico al agente, corregir y repetir con límite de intentos.</div>
<div class="note">Python también permite ciclos de feedback con pytest, Ruff y mypy/Pyright. Compararemos ambos con controles equivalentes.</div>

---
layout: default
title: 'El compilador no es el arquitecto'
---
<div class="eyebrow">07E / LÍMITES DEL DESARROLLO AGÉNTICO</div>

# Compilar <span class="rust">no significa</span> estar correcto

<div class="two">
<div class="panel" v-click><b>Qué ayuda a detectar</b><p>Tipos incompatibles, referencias inválidas y data races en Rust seguro.</p></div>
<div class="panel hot" v-click><b>Qué sigue escapando</b><p>Clips incorrectos, deadlocks, panics, clones costosos, dependencias riesgosas.</p></div>
<div class="panel" v-click><b>Reglas del agente</b><p>No unsafe, no unwrap injustificado, no dependencias nuevas sin aprobación.</p></div>
<div class="panel" v-click><b>Responsabilidad humana</b><p>Arquitectura, criterios de aceptación, revisión de diff y aprobación.</p></div>
</div>

---
layout: default
title: "Preparar el laboratorio sin tocar main"
---

<div class="eyebrow">DEMO / FEDORA</div>

# Preparar el laboratorio sin tocar main


```bash
git status --short
rustc --version; cargo --version
ollama --version; ollama list
opencode --version
curl -fsS http://localhost:11434/api/tags
```
<div class="note">Usar una carpeta temporal para las pruebas. No mostrar tokens, correos ni archivos privados en OBS.</div>

<!--
Si falla una herramienta, usar el ejemplo preparado o explicar el diagnóstico.
-->

---
layout: default
title: "Un agente local: contexto y permisos"
---

<div class="eyebrow">DEMO / OPENCODE + OLLAMA</div>

# Un agente local: contexto y permisos

<div class="two">
<div class="panel " v-click><div class="kicker">MODELO</div><b>Elegir uno instalado</b><p>Registrar nombre exacto y contexto; comprobar tool calling.</p></div>
<div class="panel hot" v-click><div class="kicker">CONTEXTO</div><b>Solo archivos necesarios</b><p>Contrato, fixtures y comandos de prueba.</p></div>
<div class="panel " v-click><div class="kicker">PERMISOS</div><b>Sin acceso irrestricto</b><p>No sudo, secretos, red externa ni cambios fuera del laboratorio.</p></div>
<div class="panel " v-click><div class="kicker">LÍMITE</div><b>Tres intentos o diez minutos</b><p>Registrar fallo y continuar con una demo manual.</p></div>
</div><div class="note">Configuración de ejemplo y prompt completo en LABORATORIO.md. No asumir compatibilidad de cualquier modelo local.</div>

<!--

-->

---
layout: default
title: 'Demo: un error que el agente puede corregir'
---
<div class="eyebrow">07D / DEMOSTRACIÓN EN VIVO</div>

# El compilador detecta <span class="rust">un valor movido</span>

<div class="two">
<div class="panel"><div class="kicker orange">ANTES · E0382</div>

```rust
fn main() {
    let title = String::from("clip");
    let moved = title;
    println!("{title} {moved}");
}
```

</div>
<div class="panel" v-click><div class="kicker">DESPUÉS · PRÉSTAMO</div>

```rust
fn main() {
    let title = String::from("clip");
    let borrowed = &title;
    println!("{title} {borrowed}");
}
```

</div>
</div>
<div class="note">Pedir al agente explicar E0382 y corregir sin clone(). Ejecutar cargo check y revisar el diff. Ejemplo didáctico, no código actual del repositorio.</div>

---
layout: default
title: 'Nuestro experimento con agentes locales'
---
<div class="eyebrow">07F / FEDORA + OPENCODE + OLLAMA</div>

# Mismo agente. <span class="accent">Misma tarea. Dos lenguajes.</span>

<div class="two">
<div class="panel" v-click><div class="kicker">PYTHON</div><b>Validar contrato Word</b><p>Tests, Ruff y comprobación de tipos con configuración explícita.</p></div>
<div class="panel hot" v-click><div class="kicker orange">RUST</div><b>Validar contrato Word</b><p>Serde, cargo check, Clippy y cargo test.</p></div>
</div>
<div class="callout">Medir intentos, tiempo, tokens si están disponibles, fallos, intervención humana y paridad funcional.</div>
<div class="note">Mismo modelo y presupuesto; fixtures idénticos; repetir en sesiones independientes. No confundir rendimiento del agente con rendimiento del binario.</div>

---
layout: default
title: 'La ruta segura es híbrida'
---

<div class="eyebrow">08 / DISEÑO DE MIGRACIÓN</div>
# Primero <span class="accent">híbrido</span>. Después, si conviene, más Rust.

<div class="two">
<div class="panel mint" v-click>
<div class="kicker">ITERACIÓN INICIAL</div>
<h3>Rust: nuevo director de orquesta</h3>
<p>Entrada CLI, configuración, validación, contratos, métricas y coordinación.</p>
</div>
<div class="panel" v-click>
<div class="kicker">BACKENDS REUTILIZADOS</div>
<h3>Python / Whisper / FFmpeg / Ollama</h3>
<p>El procesamiento probado sigue disponible detrás de adaptadores claros.</p>
</div>
</div>
<div class="callout">Un binario Rust <b>no significa</b> que todas las dependencias ni los modelos estén dentro de ese binario.</div>

---
layout: default
title: "IA útil fuera de la programación"
---

<div class="eyebrow">DIVULGACIÓN / PERSONAS</div>

# IA útil fuera de la programación

<div class="two">
<div class="panel " v-click><div class="kicker">FINANZAS</div><b>Entender gastos</b><p>Clasificar CSV local y detectar duplicados; confirmar con la persona.</p></div>
<div class="panel hot" v-click><div class="kicker">DOCUMENTOS</div><b>Comprender información</b><p>Resumir contratos o manuales con citas y revisión.</p></div>
<div class="panel " v-click><div class="kicker">MAME</div><b>Accesibilidad y juego remoto</b><p>Proyecto de controles y conexión autorizada; latencia y facilidad de uso.</p></div>
<div class="panel " v-click><div class="kicker">CLIPPING</div><b>Creadores pequeños</b><p>Transcripción, subtítulos y reutilización de contenido.</p></div>
</div><div class="note">Datos ficticios en directo. No prometer asesoría financiera ni acceso remoto sin consentimiento.</div>

<!--

-->

---
layout: default
title: "Qué nos llevamos hoy"
---

<div class="eyebrow">CIERRE / RESULTADO REAL</div>

# Qué nos llevamos hoy

<div class="two">
<div class="panel " v-click><div class="kicker">HECHO</div><b>Mostrar evidencia</b><p>Comando, test, diff o diagnóstico reproducible.</p></div>
<div class="panel hot" v-click><div class="kicker">PENDIENTE</div><b>Registrar sin prometer fechas</b><p>Qué bloqueó y qué sería útil probar después.</p></div>
<div class="panel " v-click><div class="kicker">COMUNIDAD</div><b>Preguntar por problemas reales</b><p>¿Qué tarea cotidiana te gustaría automatizar?</p></div>
<div class="panel " v-click><div class="kicker">OPEN SOURCE</div><b>Compartir lo reproducible</b><p>Código, instrucciones, limitaciones y licencia cuando corresponda.</p></div>
</div>

<!--
Cerrar aunque la demo falle. El siguiente directo puede ser otro proyecto.
-->

---
layout: default
title: "Material de consulta técnica"
---

<div class="eyebrow">ANEXO / NO ES UNA AGENDA</div>

# Material de consulta técnica

<div class="note">Abrir solo cuando una pregunta o una prueba lo requiera. Los hitos son decisiones técnicas, no episodios ni fechas.</div>

<!--
Puedes saltar directamente al anexo desde el modo presentador.
-->

---
layout: default
title: 'Mapa de módulos Python reales'
---

<div class="eyebrow">03 / INVENTARIO REAL DEL REPOSITORIO</div>
# Ocho piezas de Python que <span class="accent">debemos entender</span>

<div class="four">
  <div class="panel" v-click><div class="kicker">CONTROL</div><b>cli.py</b><small>CLI y orquestación</small></div>
  <div class="panel" v-click><div class="kicker">MULTIMEDIA</div><b>media.py</b><small>FFmpeg y render</small></div>
  <div class="panel" v-click><div class="kicker">SPEECH</div><b>transcribe.py</b><small>Backends Whisper</small></div>
  <div class="panel" v-click><div class="kicker">LLM</div><b>ollama.py</b><small>Prompts + JSON</small></div>
  <div class="panel" v-click><div class="kicker">CONTRATO</div><b>schema.py</b><small>Datos y normalización</small></div>
  <div class="panel" v-click><div class="kicker">IMAGEN</div><b>vision.py</b><small>Visión + OpenCV</small></div>
  <div class="panel" v-click><div class="kicker">ENCUADRE</div><b>framing.py</b><small>Rostro y composición</small></div>
  <div class="panel" v-click><div class="kicker">AUDIO</div><b>audio_enrich.py</b><small>Pausas y énfasis</small></div>
</div>

<div class="note">En Rust migraremos por responsabilidad, <b>no</b> línea por línea.</div>

---
layout: default
title: 'Rust en un minuto'
---

<div class="eyebrow">04 / DESCUBRIENDO EL LENGUAJE</div>
# Rust en <span class="rust">60 segundos</span>

<div class="three">
 <div class="panel" v-click><div class="num">01</div><b>Ownership</b><p>Los valores tienen un dueño; el compilador vigila préstamos y movimientos.</p></div>
 <div class="panel" v-click><div class="num">02</div><b>Tipos + Result</b><p>Los estados posibles y errores se expresan antes de ejecutar.</p></div>
 <div class="panel" v-click><div class="num">03</div><b>Sin GC</b><p>Administración de memoria sin recolector de basura tradicional.</p></div>
</div>
<div class="callout"><b>Primera sorpresa:</b> Rust puede exigir más trabajo inicial a cambio de garantías en tiempo de compilación.</div>

---
layout: default
title: 'La comparación que sí importa'
---

<div class="eyebrow">05 / PYTHON FRENTE A RUST</div>
# Dos herramientas. <span class="accent">Distintos compromisos.</span>

<table class="table-lite">
<thead><tr><th>Dimensión</th><th>Python hoy</th><th>Rust propuesto</th></tr></thead>
<tbody>
<tr><td>Experimentación con IA</td><td>Ecosistema muy maduro</td><td>Integración HTTP/FFI; ecosistema más desigual</td></tr>
<tr><td>Tipado</td><td>Dinámico + anotaciones</td><td>Estático, validado al compilar</td></tr>
<tr><td>Memoria</td><td>Gestión automática</td><td>Ownership, borrowing, sin GC tradicional</td></tr>
<tr><td>Distribución</td><td>Intérprete + dependencias</td><td>Binario posible; modelos/FFmpeg siguen externos</td></tr>
<tr><td>Curva de aprendizaje</td><td>Menor para prototipos</td><td>Más exigente al principio</td></tr>
</tbody></table>

---
layout: default
title: 'Una verdad incómoda sobre la velocidad'
---

<div class="eyebrow">06 / RENDIMIENTO REAL</div>
# ¿Rust será más rápido? <span class="rust">Depende.</span>

<div class="three">
  <div class="panel" v-click><div class="kicker">POSIBLE GANANCIA</div><b>Orquestación</b><p>Parsing, validación, asignaciones y concurrencia propia.</p></div>
  <div class="panel" v-click><div class="kicker">GANANCIA LIMITADA</div><b>Modelos de IA</b><p>Whisper y Ollama realizan el cómputo pesado fuera del lenguaje orquestador.</p></div>
  <div class="panel hot" v-click><div class="kicker orange">CUELLO DE BOTELLA</div><b>Render de video</b><p>FFmpeg y los códecs probablemente dominarán muchos tiempos.</p></div>
</div>
<div class="callout">Primero perfilamos las etapas existentes. Después decidimos qué código merece Rust.</div>

---
layout: default
title: 'Rust y la IA local: qué cambia y qué no'
---

<div class="eyebrow">07 / RUST + INTELIGENCIA ARTIFICIAL</div>
# Rust puede dirigir la IA. <span class="accent">No la reemplaza.</span>

<div class="flow">
 <div class="step" v-click><em>RUST</em><strong>CLI / PIPELINE</strong><small>clap · tokio</small></div><span class="arrow">→</span>
 <div class="step" v-click><em>HTTP</em><strong>OLLAMA</strong><small>reqwest · serde</small></div><span class="arrow">→</span>
 <div class="step" v-click><em>JSON</em><strong>SELECCIÓN</strong><small>clips candidatos</small></div><span class="arrow">→</span>
 <div class="step" v-click><em>PROCESO</em><strong>FFMPEG</strong><small>render / SRT</small></div>
</div>
<div class="two">
 <div class="panel" v-click><b>Se conserva</b><p>Modelos Ollama, archivos de entrada, herramientas externas, perfil editorial.</p></div>
 <div class="panel hot" v-click><b>Se investiga</b><p>Whisper vía proceso externo, servicio local, bindings o motor nativo compatible.</p></div>
</div>

---
layout: default
title: 'Correspondencia real entre módulos'
---

<div class="eyebrow">09 / MAPEO DE CÓDIGO</div>
# ¿Qué archivo podría tener <span class="rust">equivalente Rust?</span>

<table class="table-lite">
<thead><tr><th>Python existente</th><th>Destino Rust sugerido</th><th>Prioridad</th></tr></thead>
<tbody>
<tr><td>schema.py</td><td>domain/ + serde + validaciones</td><td>Primero</td></tr>
<tr><td>cli.py</td><td>main.rs + cli.rs + pipeline.rs</td><td>Primero</td></tr>
<tr><td>ollama.py</td><td>adapters/ollama.rs + reqwest</td><td>Segundo</td></tr>
<tr><td>media.py</td><td>adapters/ffmpeg.rs + procesos</td><td>Por etapas</td></tr>
<tr><td>transcribe.py</td><td>puerto/adapter Whisper</td><td>Por etapas</td></tr>
<tr><td>vision.py / framing.py</td><td>adaptadores o puente Python</td><td>Después</td></tr>
<tr><td>audio_enrich.py</td><td>módulo o backend existente</td><td>Después</td></tr>
</tbody></table>

---
layout: default
title: 'Primer contacto: preparar Rust en Fedora'
---

<div class="eyebrow">10 / DEMO EN TERMINAL</div>
# Comenzamos con <span class="rust">Cargo</span> en Fedora

<div class="codebox mt-5" v-click>

```bash
rustc --version
cargo --version

# Si falta Rust: usar rustup (método oficial)
# Confirmar instalación en https://rustup.rs

cargo new clipper-rs --bin
cd clipper-rs
cargo run
```

</div>
<div class="two">
 <div class="panel" v-click><b>Cargo</b><p>Gestor de dependencias, compilación y pruebas.</p></div>
 <div class="panel" v-click><b>rustc</b><p>Compilador: transforma Rust en código ejecutable.</p></div>
</div>

<!--
Si Rust no está instalado, mostrar rustup.rs; no ejecutar comandos de instalación sin leerlos.
-->

---
layout: default
title: 'Python a Rust: datos antes que algoritmos'
---

<div class="eyebrow">11 / PRIMERA MIGRACIÓN GUIADA</div>
# Del <span class="python">dataclass</span> al <span class="rust">struct</span>

<div class="two">
<div class="panel">
<div class="kicker">PYTHON · ACTUAL (SIMPLIFICADO)</div>
<div class="codebox">

```python
from dataclasses import dataclass

@dataclass
class Word:
    start: float
    end: float
    text: str
```

</div>
</div>
<div class="panel hot">
<div class="kicker orange">RUST · PROPUESTA</div>
<div class="codebox">

```rust
#[derive(Serialize, Deserialize)]
struct Word {
    start: f64,
    end: f64,
    text: String,
}
```

</div>
</div>
</div>
<div class="note">Esto es una equivalencia didáctica. Para compatibilidad JSON con el sistema actual, deben definirse nombres de campos y serialización explícitos.</div>

---
layout: default
title: 'Errores explícitos: Option y Result'
---

<div class="eyebrow">12 / RUST EN LA PRÁCTICA</div>
# En vez de confiar en que todo salga bien… <span class="accent">declaramos los fallos.</span>

<div class="two">
  <div class="panel" v-click><div class="kicker">OPTION&lt;T&gt;</div><h3>Puede faltar un valor</h3><p>Ejemplo: un modelo de visión puede no estar disponible.</p></div>
  <div class="panel hot" v-click><div class="kicker orange">RESULT&lt;T, E&gt;</div><h3>Una operación puede fallar</h3><p>Ejemplo: Ollama no responde o FFmpeg termina con error.</p></div>
</div>
<div class="codebox mt-5" v-click>

```rust
fn validate_range(start: f64, end: f64) -> Result<(), String> {
    if !start.is_finite() || !end.is_finite() || end <= start {
        return Err("rango inválido".to_string());
    }
    Ok(())
}
```

</div>

---
layout: default
title: 'Ownership sin miedo'
---

<div class="eyebrow">13 / CONCEPTO NUEVO</div>
# <span class="rust">Ownership</span>: ¿quién es dueño del texto?

<div class="codebox mt-5" v-click>

```rust
let titulo = String::from("Un clip sobre Rust");
let prestamo = &titulo;       // solo lo leemos
println!("{prestamo}");       // no movemos su propiedad

let nuevo_dueno = titulo;     // movimiento
println!("{nuevo_dueno}");    // correcto
```

</div>
<div class="three">
<div class="panel" v-click><b>String</b><p>Dato propio que puede crecer.</p></div>
<div class="panel" v-click><b>&amp;str</b><p>Vista prestada de texto.</p></div>
<div class="panel" v-click><b>El compilador</b><p>Detecta ciertos usos inválidos de memoria.</p></div>
</div>

---
layout: default
title: 'La nueva arquitectura propuesta'
---

<div class="eyebrow">14 / ARQUITECTURA OBJETIVO</div>
# Ports & Adapters <span class="accent">sin sobreingeniería</span>

<div class="flow">
 <div class="step" v-click><em>ENTRADA</em><strong>CLI Rust</strong><small>flags / config</small></div><span class="arrow">→</span>
 <div class="step" v-click><em>CORE</em><strong>Pipeline</strong><small>casos de uso / errores</small></div><span class="arrow">→</span>
 <div class="step" v-click><em>PUERTOS</em><strong>Interfaces</strong><small>Whisper / LLM / media</small></div><span class="arrow">→</span>
 <div class="step" v-click><em>ADAPTADORES</em><strong>Procesos + HTTP</strong><small>FFmpeg · Ollama · Python</small></div>
</div>
<div class="two">
 <div class="panel" v-click><b>Regla 1</b><p>La lógica de negocio no conoce comandos CLI concretos ni URLs Ollama.</p></div>
 <div class="panel" v-click><b>Regla 2</b><p>Sin abstracciones genéricas hasta que haya al menos un caso que las justifique.</p></div>
</div>

---
layout: default
title: 'Herramientas del stack Rust'
---

<div class="eyebrow">15 / STACK CANDIDATO</div>
# No migramos “con fe”: <span class="accent">elegimos piezas</span>

<div class="three">
  <div class="panel" v-click><div class="kicker">CLI</div><b>clap</b><p>Opciones, ayuda y argumentos.</p></div>
  <div class="panel" v-click><div class="kicker">DATOS</div><b>serde / serde_json</b><p>Contratos JSON y conversión de tipos.</p></div>
  <div class="panel" v-click><div class="kicker">HTTP</div><b>reqwest</b><p>Cliente para Ollama local.</p></div>
  <div class="panel" v-click><div class="kicker">ASYNC</div><b>tokio</b><p>E/S concurrente y procesos.</p></div>
  <div class="panel" v-click><div class="kicker">ERRORES</div><b>thiserror / anyhow</b><p>Errores de dominio y contexto.</p></div>
  <div class="panel" v-click><div class="kicker">OBSERVABILIDAD</div><b>tracing</b><p>Logs y duración por etapa.</p></div>
</div>
<div class="note">Son propuestas, no dependencias añadidas al repositorio. Decidiremos versiones y compatibilidad al implementarlas.</div>

---
layout: default
title: 'La misión en seis hitos'
---

<div class="eyebrow">16 / ROADMAP VERIFICABLE</div>
# Seis hitos. <span class="accent">Cada uno demostrable.</span>

<div class="three">
 <div class="panel" v-click><div class="kicker">M0 · MEDIR</div><b>Baseline Python</b><p>Fixture fijo, salidas y tiempos actuales.</p></div>
 <div class="panel" v-click><div class="kicker">M1 · MODELAR</div><b>Contrato Rust</b><p>Tipos, JSON, validación y tests.</p></div>
 <div class="panel" v-click><div class="kicker">M2 · CONECTAR</div><b>CLI + Ollama</b><p>Petición local y respuesta estructurada.</p></div>
 <div class="panel" v-click><div class="kicker">M3 · PROCESAR</div><b>FFmpeg + Whisper</b><p>Adaptadores compatibles.</p></div>
 <div class="panel" v-click><div class="kicker">M4 · COMPARAR</div><b>Paridad de salida</b><p>Metadatos, subtítulos, video y errores.</p></div>
 <div class="panel hot" v-click><div class="kicker orange">M5 · DECIDIR</div><b>Benchmark + decisión</b><p>Seguir híbrido, ampliar o detener.</p></div>
</div>

---
layout: default
title: 'Cómo saber si nuestra migración funciona'
---

<div class="eyebrow">17 / CRITERIOS DE ACEPTACIÓN</div>
# ¿Cómo demostrar que <span class="accent">no rompimos nada?</span>

<div class="two">
 <div class="panel" v-click><div class="kicker">COMPATIBILIDAD</div><b>Contrato estable</b><p>Leer la misma transcripción; producir JSON válido; preservar rangos de tiempo y nombres de salida.</p></div>
 <div class="panel" v-click><div class="kicker">COMPORTAMIENTO</div><b>Paridad observable</b><p>Render 9:16, subtítulos legibles, audio correcto, fallbacks y errores claros.</p></div>
 <div class="panel" v-click><div class="kicker">ESTABILIDAD</div><b>Pruebas automáticas</b><p>Fixtures, tests unitarios, integración, fallos de Ollama y FFmpeg.</p></div>
 <div class="panel hot" v-click><div class="kicker orange">DECISIÓN</div><b>Medición reproducible</b><p>Al menos tres ejecuciones del mismo escenario, condiciones registradas y mediana.</p></div>
</div>

---
layout: default
title: 'Benchmark justo entre Python y Rust'
---

<div class="eyebrow">18 / LA PRUEBA DE LA VERDAD</div>
# Python <span class="vs">VS</span> Rust: <span class="accent">misma tarea, mismo PC</span>

<table class="table-lite">
<thead><tr><th>Medida</th><th>Qué comparar</th><th>Qué evitar</th></tr></thead>
<tbody>
<tr><td>Tiempo total</td><td>Mediana por escenario</td><td>Prometer porcentajes sin medir</td></tr>
<tr><td>Tiempo por etapa</td><td>Whisper / Ollama / render / overhead</td><td>Atribuir FFmpeg a Rust</td></tr>
<tr><td>RAM / CPU</td><td>Pico de proceso y sistema</td><td>Comparar modelos distintos</td></tr>
<tr><td>Calidad</td><td>JSON, encuadre, audio, subtítulos</td><td>Confundir rapidez con calidad</td></tr>
<tr><td>Operación</td><td>Instalación, fallos, mantenibilidad</td><td>Ignorar costo de migración</td></tr>
</tbody></table>

<div class="note">Cachear o desactivar etapas pesadas cuando se mida solo el costo de la orquestación.</div>

---
layout: default
title: 'Lo bueno, lo malo y el costo oculto'
---

<div class="eyebrow">19 / EVALUACIÓN SIN FANATISMO</div>
# Lo bueno, lo malo y <span class="rust">lo que cuesta aprender</span>

<div class="three">
 <div class="panel mint" v-click><div class="kicker">A FAVOR</div><b>Rust</b><p>Seguridad de memoria; errores explícitos; CLI desplegable; concurrencia; tipado fuerte.</p></div>
 <div class="panel hot" v-click><div class="kicker orange">EN CONTRA</div><b>Rust</b><p>Ownership y lifetimes; tiempos de compilación; fricción FFI; menor comodidad en exploración ML.</p></div>
 <div class="panel" v-click><div class="kicker">SIGUE SIENDO FUERTE</div><b>Python</b><p>Experimentos rápidos; tooling ML; bibliotecas maduras; menor esfuerzo para iterar modelos.</p></div>
</div>
<div class="callout">Una migración exitosa también puede concluir: <b>“Rust para el core; Python para los modelos”</b>.</div>

