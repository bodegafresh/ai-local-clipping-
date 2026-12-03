# Presentación: Cómo funciona la fábrica de clips con IA local

Charla Slidev para público general sobre el pipeline real del proyecto `ai-local-clipping`.

## Ejecutar

```bash
cd docs/clipping01/slides/clipping_pipeline
npm install
npm run dev
```

Abrir <http://localhost:3030>.

## Exportar

```bash
npm run build
npm run export
```

También se puede reutilizar el `node_modules` ya instalado en `../clipping_opensource` si se prefiere evitar otra instalación.

## Estructura

- `slides.md`: portada, índice de secciones y cierre.
- `sections/01-arquitectura.md`: módulos, responsabilidades y contratos entre bloques.
- `sections/02-pipeline.md`: los doce pasos, desde la entrada hasta la entrega.
- `sections/03-imagen-y-audio.md`: encuadre 9:16, diagramas, webcam, subtítulos y audio.
- `sections/04-ia-y-edicion.md`: prompts, selección, visión, rendimiento y pruebas.
- `sections/05-entregables-y-limites.md`: archivos generados, comandos y límites honestos.
- `style.css`: tema visual compartido con la presentación anterior.
