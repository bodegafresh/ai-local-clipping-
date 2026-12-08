# Laboratorio reproducible
Ejecutar desde la carpeta de la presentación. No modificar main. Los ejemplos son didácticos, no código de producción.

```bash
LAB=$(mktemp -d)
cp lab/ownership*.rs lab/expenses.csv "$LAB/"
cd "$LAB"
rustc ownership.rs -o demo
# Se espera E0382; no es un fallo del material.
rustc ownership_fixed.rs -o demo-fixed && ./demo-fixed
```

## Agente local
```bash
ollama list
opencode --version
curl -fsS http://localhost:11434/api/tags
```
En OpenCode configurar un proveedor compatible con Ollama siguiendo la documentación de la versión instalada. Ejemplo de `opencode.json` (reemplazar MODELO_INSTALADO por el identificador real; no publicar credenciales):
```json
{"$schema":"https://opencode.ai/config.json","provider":{"ollama":{"npm":"@ai-sdk/openai-compatible","name":"Ollama local","options":{"baseURL":"http://localhost:11434/v1"},"models":{"MODELO_INSTALADO":{"name":"Modelo local"}}}},"model":"ollama/MODELO_INSTALADO","permission":{"edit":"ask","bash":"ask","webfetch":"deny"}}
```
Verificar sintaxis y soporte de herramientas en la versión instalada. Ejecutar `opencode` desde el laboratorio. Las aprobaciones no sustituyen aislamiento del sistema; no otorgar permisos globales. No mostrar secretos en pantalla.

### Prompt para el agente
> Inspecciona únicamente ownership.rs. Reproduce el error con rustc. Explica E0382 en lenguaje cotidiano. Corrige mediante préstamo, sin clone, unsafe ni dependencias. No leas ownership_fixed.rs ni otros archivos. Pide aprobación antes de ejecutar comandos o editar. Compila, ejecuta y muestra el diff y evidencia. Máximo tres intentos. Si no puedes, informa el bloqueo sin inventar resultados.

Para evitar que el agente vea la solución, retirar ownership_fixed.rs del directorio antes de iniciar el agente o crear otro laboratorio que solo contenga ownership.rs.

## Comparación contractual opcional
Usar una tarea idéntica en Python y Rust: validar un registro Word con inicio y fin finitos, inicio no negativo, fin mayor que inicio, texto no vacío; preservar claves JSON en español. Preparar fixtures válidos e inválidos y pruebas independientes antes de entregar el prompt. Mismo modelo, presupuesto, contexto equivalente y sesiones nuevas. No permitir cambios a las pruebas. En Python usar pytest y chequeo estático si está disponible; Rust cargo check, test y clippy. Registrar tiempos de instalación aparte. Repetir en otra ocasión solo si aporta valor; una ejecución es demostración, no benchmark concluyente.

| Lenguaje | Modelo | Tiempo | Intentos | Tests | Tokens si disponibles | Intervenciones | Resultado |
|---|---|---|---|---|---|---|---|
| Python | | | | | | | |
| Rust | | | | | | | |

## Aplicación cotidiana opcional
Usar expenses.csv (ficticio). Pedir al agente un resumen por categoría y marcar posibles duplicados sin borrar registros. Comprobar manualmente: total bruto 26.000 CLP; transporte 5.000 CLP; dos filas iguales son candidatos, no prueba de duplicación. No conectar bancos ni realizar pagos.
