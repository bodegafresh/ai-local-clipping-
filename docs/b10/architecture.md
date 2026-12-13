# Arquitectura y contratos de B10

```mermaid
flowchart TD
    S["Archivo local o adquisición"] --> T["Transcripción y evidencias"]
    T --> P["Decisiones y mapa temporal"]
    P --> R["MP4 depurado y validación"]
    R --> H["Revisión y versiones"]
    T --> C["Clipping existente"]
    R --> C
    C --> E["MP4, subtítulos y copy"]
```

## Identidad, versiones y estado

La sesión vincula el SHA-256 del contenido de entrada con una ruta resoluble y una URL de adquisición opcional. El original local se referencia. Para URL se guarda el archivo descargado una vez en `source/`. Dentro de la sesión quedan la transcripción, el enriquecimiento y los metadatos técnicos en `analysis/`. Un mismo video puede tener más de una sesión cuando se usan destinos explícitos.

Los resultados se guardan en `versions/vNNN/`. Durante el render se escribe en un directorio temporal. Solo se publica una carpeta de versión cuando el archivo audiovisual supera la validación y los demás artefactos ya existen. El manifiesto indexa la huella de todos ellos. La revisión humana y las referencias de publicación se registran en `review_history.json` y `publications.json`. El estado inicial de revisión es `NOT_REVIEWED`. El registro de publicación identifica versión o fuente original y su dominio, con verificación `user_declared`.

| Artefacto | Contrato |
| --- | --- |
| `edited.mp4` | Video largo con orientación de la fuente y pistas de audio conservadas |
| `edit_plan.json` | EDL versionada con fuente, configuración, decisiones, intervalos y evidencias |
| `timeline_map.json` | Correspondencias entre tramos conservados y su posición depurada |
| `edited_transcript.json` y `.srt` | Transcripción y subtítulos en la línea temporal depurada |
| `enrichment.json` | Evidencias reutilizables por el clipping; recalcula pausas e invalida énfasis que se deben volver a medir |
| `validation.json` | Duración esperada y medida, tolerancia, orientación, número de pistas y diferencias de inicio y fin |
| `edit_report.json` y `.html` | Resumen de edición y ayuda local para revisar cada decisión |
| `manifest.json` | Versión, procedencia, perfil y huellas verificables |

## Decisiones y tiempo

Una EDL de esquema 1 contiene `source_sha256`, `duration` y `decisions`. Cada decisión trae `id`, `start`, `end`, `category`, `action`, `origin`, `reason`, `confidence`, `evidence`, `semantic_risk` y `visual_risk`. Al importar una corrección se valida la identidad, el rango, los IDs únicos y la compatibilidad visual y de voz. En un conflicto se protege primero `KEEP`. `REVIEW` deja el contenido intacto. `REMOVE` y `SHORTEN` modifican solo el intervalo declarado.

El umbral predeterminado de silencio es estrictamente mayor de 90 s. El detector usa un piso conservador de −45 dB. La evidencia de energía, ausencia de solapamiento con transcripción y estabilidad visual favorece el corte. El muestreo de pantalla a 4 Hz protege cambios observados dentro de la pausa, pero puede omitir cambios pequeños, puramente cromáticos o muy breves. `--source-edit-visual off` conserva los candidatos que no se pueden verificar. Las muletillas acústicas necesitan límites de palabra y ambos bordes silenciosos. Un marcador como «ya», «bueno» u «o sea» queda intacto. Las repeticiones y reinicios exactos pueden evaluarse en los perfiles más intensivos, siempre con filtros deterministas. Otras categorías ambiguas quedan como revisión humana.

`SOURCE_EDITOR` usa el cliente existente de Ollama con contrato JSON y presupuesto total, limitado a 24 solicitudes. El modelo puede sugerir IDs candidatos y el motor decide si la operación es viable. Si falta Ollama, la evidencia determinista sigue disponible. `conservative` limita las sugerencias a sonidos de vacilación, `balanced` considera también repeticiones delimitadas y `aggressive` permite márgenes menores. Todos comparten protecciones. El usuario puede seleccionar el modelo con `--source-edit-model` o `CLIPS_OLLAMA_SOURCE_EDITOR_MODEL`.

Los intervalos son semiabiertos `[inicio, fin)`. Un instante eliminado carece de mapeo hacia el depurado. En una unión, el instante depurado corresponde al inicio del tramo posterior. En el final exacto se conserva el límite final del último tramo retenido. Un clip que cruza una unión conserva **todos** sus intervalos originales discontinuos. Los tiempos del enlace corresponden a la publicación declarada. El render busca preservar la frecuencia variable y valida la duración con una tolerancia que depende de los cuadros, de 0,12 a 0,5 s. La medición de extremos no certifica por sí sola la sincronía perceptual en cada unión.

## Checkpoints, privacidad y recuperación

`--resume` reutiliza versiones verificadas y evidencias por fuente, segmentos, configuración y modelo. `--force-stage` admite `source_edit_acoustic`, `source_edit_visual`, `source_edit_analysis`, `source_edit_render` y `source_edit_validation`. Cambiar el perfil conserva la transcripción compatible. Cambiar solo la referencia de publicación actualiza campos derivados mediante `--source-edit-refresh` y mantiene el hash del MP4.

Para reubicar un original, llama a `clips /nueva/ruta.mp4 --source-edit-session "$sesion" --source-edit only --resume`. Se comprueba el SHA-256 antes de aceptar la ruta. Si el depurado fue movido, puedes restaurarlo con `clips "$sesion" --source-edit review --source-edit-action restore-artifact --source-edit-version v001 --source-edit-artifact /nueva/ruta.mp4`. Se verifica la huella y se recupera una copia cuando falta el archivo del destino. Si el destino ya contiene un MP4 dañado, muévelo fuera de la versión antes de recuperar la copia buena.

Los archivos de análisis y revisión son locales y pueden contener datos privados. El editor exige Ollama en loopback. El procesamiento con `--offline` omite limpiadores de audio opcionales que podrían requerir descargas. Este flujo conserva la información temporal para aplicar redacciones, pero por sí solo no enmascara datos personales. Puedes medir el rendimiento original frente al depurado después de importar el manifiesto en B09 y vincular publicaciones reales, usando `--group-by source_kind` o `--group-by source_edit_profile`. Sigue siendo una comparación descriptiva.
