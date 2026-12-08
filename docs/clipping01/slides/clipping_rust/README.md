# Episodio 03 · Agentes de IA, Rust y tecnología aplicada

Presentación **Slidev**, diseñada para grabar en OBS sobre Fedora. Continúa las dos presentaciones en `../clipping_opensource` y `../clipping_pipeline` con identidad oscura, acentos cian/naranja, animaciones `v-motion`, aparición progresiva `v-click`, código legible y notas del presentador.

## Instalar y abrir

```bash
cd docs/clipping01/slides/clipping_rust
npm install
npm run check
npm run dev
```

Abrir http://localhost:3030. OBS puede capturar la ventana del navegador; F11 para pantalla completa. Para cambiar diapositivas: flechas. Los clics progresivos construyen el argumento gradualmente. La presentación no necesita fuentes, imágenes o scripts externos.

## Exportar

```bash
npm run build
npm run export
```

La exportación PDF puede requerir que Playwright instale Chromium. Si se usa sin conexión, ejecutar antes `npm install` mientras haya conectividad.

## Qué contiene

- `slides.md`: 40 diapositivas en 16:9 y notas en comentarios HTML.
- `style.css`: ajuste para evitar el diálogo flotante visto en emisiones previas.
- `scripts/check-slides.mjs`: chequeo estático de estructura y riesgo de diagramas cortados.
- `GUIA_DIRECTO.md`: apertura, ritmo, demo, cortes y CTA.
- `PLAN_MIGRACION.md`: decisiones técnicas, etapas y criterios de paridad.

## Alcance y precisión

La presentación parte de los módulos y los comandos reales del `main` revisado el 5 de diciembre de 2026. **No implementa una migración de código**: explica la ruta propuesta, sus incertidumbres y las pruebas que permitirán elegir. La integración Rust de Whisper sigue siendo una decisión de arquitectura a validar. Nada garantiza una aceleración del tiempo total si domina FFmpeg, Whisper u Ollama.

## Portabilidad y legibilidad

Los diagramas de arquitectura están construidos con tarjetas y conectores HTML/CSS dentro del lienzo, en lugar de Mermaid con dimensiones impredecibles. El diseño evita tablas extensas y conserva márgenes internos. En caso de tamaños de pantalla extremos, verificar la salida final con `npm run build` y una prueba en el monitor usado por OBS.

## V3
Ruta principal flexible de 90–120 minutos y anexo técnico. Consultar GUIA_DIRECTO.md, FUENTES.md y LABORATORIO.md. Los ejemplos de lab/ no modifican el pipeline.
