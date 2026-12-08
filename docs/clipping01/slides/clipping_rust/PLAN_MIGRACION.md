> Los hitos siguientes son dependencias técnicas, no una agenda de directos ni fechas comprometidas. Consultar FUENTES.md para evidencia científica.

# Plan técnico · Migración progresiva Python → Rust

**Repositorio:** `bodegafresh/ai-local-clipping-` · Basado en la estructura de `main` revisada el 05-12-2026.

## Inventario confirmado
- `clipper/cli.py`: CLI, ejecución y `StageTimer`.
- `clipper/schema.py`: `Word`, `Segment`, `Transcript`, `ClipSettings`, contratos y normalización.
- `clipper/ollama.py`: prompts, JSON estructurado y cliente Ollama.
- `clipper/transcribe.py`: `faster-whisper`, `openai-whisper` y CLI.
- `clipper/media.py`: operaciones FFmpeg, resolución y render.
- `clipper/vision.py`: visión y detección de layout.
- `clipper/framing.py`: encuadre.
- `clipper/audio_enrich.py`: enriquecimiento acústico.
- `tests/test_clipper.py`: batería de pruebas Python existente.

## Decisiones
1. No realizar traducción línea a línea; desacoplar contratos y backends.
2. Mantener Python disponible como implementación de referencia, no desactivarlo hasta alcanzar paridad.
3. Mantener procesos y modelos externos cuando sea razonable: FFmpeg, yt-dlp, Ollama, Whisper.
4. Empezar por un contrato Rust de `Transcript`, `Word` y `ClipCandidate` con `serde` y campos de salida compatibles en español.
5. Introducir contratos claros para fallos de subprocess, tiempos agotados, errores de LLM y JSON no válido.
6. No prometemos compatibilidad bit a bit de MP4 ni respuestas LLM idénticas; medimos metadatos e invariantes, y usamos fixtures deterministas para tests.

## Hitos
| Hito | Entrega | Prueba |
|---|---|---|
| M0 | Fixtures Python y baseline | `python3 -m unittest discover -s tests -v`, tiempos, JSON |
| M1 | crate Rust + tipos + validadores | `cargo test`, roundtrip JSON compatible |
| M2 | CLI `clap`, Ollama `reqwest` | servidor simulado y fallo controlado |
| M3 | adaptadores FFmpeg / Whisper | ejecución con archivos y transcripción cacheada |
| M4 | salida integrada | MP4 9:16, SRT, JSON, metadatos y revisión auditiva |
| M5 | comparación y decisión | mediana de >=3 ejecuciones por escenario |

## Arquitectura candidata
```text
clipper-rs/
  Cargo.toml
  src/
    main.rs
    cli.rs
    domain/{mod.rs,transcript.rs,clip.rs}
    pipeline.rs
    adapters/{mod.rs,ollama.rs,ffmpeg.rs,whisper.rs}
    errors.rs
  tests/
    contracts.rs
    integration.rs
```
Es un **diseño propuesto**, todavía no existe en el repositorio.

## Riesgos
- Reimplementar Whisper puede costar más de lo que aporta; mantener puente Python si conviene.
- `faster-whisper` y aceleradores dependen de backends y hardware; no extrapolar CUDA a Fedora/AMD sin comprobar.
- `FFmpeg` y Ollama dominan cómputo; optimizar solo los controladores puede cambiar poco el tiempo total.
- Comportamiento no determinista de LLM: fijar parámetros y usar fixtures para comprobación contractual.
- Herramientas de descarga, archivos y prompts: validar entradas y usar `Command` sin shell interpolado.
- Distribución: un binario Rust no empaqueta automáticamente modelos ni `ffmpeg`.

## Métricas de comparación
- Tiempo total y etapas; condiciones térmicas/hardware y versiones.
- Pico de memoria y uso de CPU cuando aplique.
- Determinismo de serialización y validaciones.
- Tasa de fallas, trazabilidad y facilidad de instalación.
- Calidad perceptiva de clips (evaluación humana), SRT y audio.

## Fuentes útiles
- https://doc.rust-lang.org/book/
- https://doc.rust-lang.org/cargo/
- https://docs.rs/serde/
- https://docs.rs/clap/
- https://docs.rs/tokio/
- https://github.com/ollama/ollama/blob/main/docs/api.md

## Experimento de desarrollo agéntico
Usar OpenCode con Ollama (modelo local disponible) o Codex, manteniendo el mismo agente y modelo para cada comparación. Definir fixtures JSON de Word/Transcript y casos inválidos antes de generar código. Comparar Python con pytest, Ruff y mypy/Pyright frente a Rust con Cargo. Registrar tiempo, iteraciones, tokens si disponibles, intervención humana, pruebas y diff. No cambiar tests para hacerlos pasar. Limitar a tres intentos de reparación por tarea; revisión humana antes de commit.

```bash
cargo fmt --check
cargo check --message-format=json
cargo clippy --all-targets -- -D warnings
cargo test
```

### Referencias de 2026
- Rust Foundation / JetBrains, Symposium: https://rustfoundation.org/media/your-ai-agent-is-writing-rust-but-is-it-good-explore-on-this-upcoming-livestream/
- Generative Compilation: https://arxiv.org/abs/2607.13921
- Rust-SWE-bench: https://arxiv.org/abs/2602.22764
- Riesgos del código generado: https://www.ardanlabs.com/news/2026/writing-better-rust-with-ai-coding-agents-what-the-compiler-cant-catch
