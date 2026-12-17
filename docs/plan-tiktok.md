# Plan de crecimiento en TikTok para ai-local-clipping

## Objetivo y audiencia

Durante cuatro semanas, probar qué formatos convierten espectadores en seguidores. La audiencia inicial propuesta son desarrolladores hispanohablantes que quieren automatizar tareas con Python e IA local. Validar esta hipótesis con preguntas reales de la audiencia.

**Promesa para la biografía** — «Python e IA local en español. Te muestro el fallo, el código y la prueba».

Fijar tres videos que cumplan esa promesa. Uno presenta el resultado del proyecto, otro resuelve un problema frecuente y el tercero responde una pregunta de la comunidad. Usar portadas con una pregunta legible, por ejemplo «¿Por qué se cortó mi frase?».

## Diagnóstico de la grabación de prueba

En la versión v001 de la sesión local, la primera frase transcrita aparece a los 36 segundos y comprueba la transmisión. El informe de edición registra 53:02 de material, cero cortes y estado `DEGRADED`. Entre 31:19 y 36:34 se conservó un posible silencio para revisión porque pudo haber actividad visual o faltar evidencia. Revisar la pantalla antes de recortar. Son resultados de la edición del video largo, no una evaluación de los clips finales.

Usar el directo para descubrir historias. Al resolver cada problema, grabar una segunda explicación breve con el resultado ya disponible. Así el selector puede encontrar una idea completa incluso cuando el diagnóstico original tomó varios minutos.

## Rutina de grabación

1. Antes de abrir OBS, escribir una pregunta, una demostración y la siguiente pregunta de la serie. Preparar datos ficticios y ocultar credenciales, chats y notificaciones.
2. Grabar diez segundos de prueba. Escuchar con audífonos y comprobar en el teléfono que se lee la línea clave. Ampliar el editor, ocultar paneles y mantener la acción lejos del borde derecho y la parte inferior. Si se reutiliza una grabación horizontal, concentrar la demostración en una región que quepa en vertical.
3. Hablar hacia el micrófono a distancia constante. Evitar música durante la explicación. Dejar un segundo de pausa antes y después de cada toma para facilitar el corte.
4. Mostrar el resultado desde el primer cuadro. Nombrar la herramienta y el problema en voz alta. Sustituir «acá está» por «el informe muestra cero cortes». Hacer una pausa breve al señalar la evidencia y mantenerla visible mientras se explica.
5. Grabar dos aperturas por idea y repetir el bloque completo si cambia el sentido. Cerrar con una sola invitación relacionada con la próxima demostración.

### Guion de 35 segundos para grabar hoy

| Tiempo | Voz | Pantalla |
| --- | --- | --- |
| 0–3 s | «¿Por qué mi editor dejó cinco minutos de silencio?» | Informe ampliado con el intervalo |
| 3–10 s | «Le pasé un directo de 53 minutos y me devolvió cero cortes». | Duración y contador de cortes |
| 10–23 s | «Sin voz todavía puede haber una demo. Si el programa no puede descartar actividad en pantalla, deja el tramo para revisión». | Advertencia del informe y línea de tiempo |
| 23–30 s | «Antes de borrar, reviso qué se ve al principio, en medio y al final». | Mostrar la revisión real y explicar la decisión |
| 30–35 s | «Sígueme si quieres ver cómo compruebo que el corte respeta cada frase». | Avance de la prueba siguiente |

Apertura alternativa con resultado concreto — «Procesé 53 minutos de video y mi editor hizo cero cortes». Grabar la continuación antes de prometerla.

## Producción con las herramientas actuales

Crear una carpeta distinta por grabación. Desde la raíz, con el paquete instalado, FFmpeg disponible y Ollama preparado, ejecutar:

```bash
mkdir -p clips/demo01
clips grabacion.mp4 --style educar --clips 4 --min-duration 25 --max-duration 45 \
  --render-dir clips/demo01 -o clips/demo01/clips.json
clips-social init
clips-social import --clips clips/demo01/clips.json
clips-social dashboard
```

El rango es una hipótesis de trabajo. Revisar cada MP4 sin audio y luego con audio. Descartar inicios a mitad de frase, ejemplos sin desenlace y subtítulos que alteren nombres técnicos. Comparar con un render separado usando `--viral-fx off` si el zoom distrae. Esa opción cambia varios efectos a la vez.

Tras publicar, vincular la publicación con su versión según la [guía B09](b09/README.md). Registrar las métricas observadas con la plantilla de esa guía. Consultar `clips-social report --window 24h` y repetir con `168h`.

## Criterios de evaluación del modo TikTok

Consulta las [opciones implementadas](../README.md#b11b15--clips-y-seguimiento-de-series-en-tiktok). El análisis editorial local se aplica después de la validación visual. Las pruebas con cuentas reales y la revisión de legibilidad en teléfono siguen pendientes.

| Prioridad | Objetivo | Criterio de aceptación |
| --- | --- | --- |
| 1 | En `clipper/social/analytics.py` y el panel, calcular seguidores atribuidos por mil vistas y mostrar la cobertura de datos. | 3 seguidores en 1.500 vistas dan 2 por mil. Cero vistas o atribución ausente dan «sin dato». Cero seguidores observados con vistas positivas dan 0. |
| 2 | En `selection.py` y `ollama.py`, evaluar los tres primeros segundos hablados, la autonomía del fragmento y la presencia de una prueba o conclusión. Guardar motivos y tiempos en el JSON. | En una prueba con saludo, frase incompleta y demostración, priorizar la demostración. Si falta evidencia, marcar para revisión. |
| 3 | En `editorial.py`, generar dos aperturas basadas en la transcripción y un cierre ligado a una serie configurada por el creador. | Distinguir texto sugerido de voz grabada. Evitar prometer episodios sin confirmar o inventar resultados. |
| 4 | En `media.py`, `schema.py` y la CLI, separar controles del título, zoom y sonidos. Añadir una vista previa vertical para revisar superposiciones. | Mantener título y subtítulos sin zoom ni sonidos. Verificar en móvil que la línea de código clave queda visible. |

Cubrir los cambios con pruebas en `tests/` y una exportación real en `tests/integration/`. Comparar el selector actual y el nuevo sobre las mismas grabaciones, contando cuántos candidatos se publicarían sin volver a cortar.

## Experimento editorial de cuatro semanas

Publicar cuatro piezas semanales como ritmo inicial sostenible. Alternar dos series, «Depuración en vivo» y «Construyo mi editor con Python». Preparar dos pares por semana con temas de dificultad comparable. En cada par, abrir un video con pregunta y el otro con resultado. Alternar el orden y mantener similares duración, horario, edición y cierre.

- **Semana 1.** Mostrar cero cortes, revisión de silencios, subtítulos técnicos y el paso de horizontal a vertical.
- **Semana 2.** Mostrar cómo recuperar una ejecución, revisar una frase cortada, comparar efectos y reutilizar una transcripción.
- **Semana 3.** Convertir preguntas frecuentes en demostraciones. Registrar la pregunta original y responder al comentario con el video cuando corresponda.
- **Semana 4.** Repetir los temas con mayor interés usando ejemplos nuevos. Esperar siete días desde la última publicación para cerrar el análisis.

El adaptador de TikTok en `clipper/social/tiktok.py` obtiene vistas, likes, comentarios y compartidos. Cuando una fuente muestre seguidores atribuidos al video, registrar `attributed_followers` manualmente con las vistas del mismo momento y origen. Calcular 1.000 × seguidores atribuidos / vistas. Comparar medianas a siete días y mostrar cuántos videos tienen datos. Separar promoción pagada y orgánica.

Si falta atribución, seguir el cambio neto semanal de la cuenta y usar compartidos por mil vistas y retención disponible como señales secundarias. Evitar asignar ese crecimiento a un video. Con 16 piezas, tratar los resultados como exploratorios. Si la ventaja depende de un solo video o cambia entre series, repetir el ensayo antes de ajustar el selector.

La [guía creativa de TikTok para anuncios](https://ads.tiktok.com/business/en/guides/video-advertising-guide) orienta el encuadre vertical, las zonas seguras y la apertura. Validar su utilidad para esta cuenta con publicaciones orgánicas.
