# Social patch
- Prompts de selección y ranking: voz directa, CTA específico, utilidad y hashtags.
- Sanitización determinista de campos editoriales y hooks; patrones conocidos, no garantía lingüística universal.
- Exportación compartida sin enlaces y comentario separado; campos anteriores conservados.
- Filtro final tras visión, incluido fallback heurístico; 22 palabras o 8 en gaming con evidencia acústica; override positivo. Fallback marcado en razón y advertencias.
- Sin dependencias nuevas. Se actualizaron tres expectativas de pruebas por el contrato de salida nuevo y se añadieron siete pruebas.
- Validación unitaria local: 68 pruebas. No se ejecutó un directo real con Ollama/Whisper ni se midió alcance social.
- El instalador respalda archivos afectados y restaura si fallan las pruebas. No cambia rama ni hace commits.
