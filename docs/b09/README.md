# B09 · Analítica social y feedback editorial

B09 añade un flujo local para vincular versiones de clips con publicaciones, conservar observaciones y revisar cambios editoriales basados en evidencia. Funciona con importaciones manuales y sin Ollama. El CLI audiovisual conserva sus etapas B01–B08, sus checkpoints y su ejecución independiente de las redes sociales.

## Entrega y estado

| Función | Estado |
|---|---|
| SQLite, importación de metadatos históricos, métricas manuales y asociación explícita | Implementadas y verificadas localmente |
| Display API y Login Kit Desktop | Implementados y verificados con HTTP simulado. El uso real depende de la revisión de la app, permisos y prueba con cuenta autorizada |
| YouTube e Instagram | Importación manual disponible. Adaptadores automáticos pendientes de verificación de APIs y permisos |
| Dashboard, estadística, experimentos y feedback versionado | Implementados y verificables sin Ollama |
| Analista mediante Ollama | Contrato y fallback verificados localmente. Cada modelo instalado requiere una prueba de calidad propia |
| Accounts Insights de TikTok API for Business | Integración futura. Requiere solicitud de acceso y un caso de uso elegible |

La referencia de partida fue `08805267a83bbc4df930f78636c849ebec47fb44`. Antes de editar se ejecutaron 149 pruebas unitarias y 2 de integración, todas aprobadas. El entorno de ejecución verificado tenía Python 3.12.16 y FFmpeg 7.1.6. El código social usa la biblioteca estándar y mantiene la sintaxis de Python 3.10. Queda por validar el conjunto de dependencias audiovisuales en el Fedora y Python 3.15.2 reportados.

La observación del 11/12/2026 en la cuenta `@bodegafresh_dev` registró 112 seguidores y 573 me gusta acumulados. Diez publicaciones anteriores promediaron 142 vistas y dos posteriores promediaron 407, una diferencia descriptiva de 186,6 %. Otra publicación histórica de automatización financiera tenía unas 10.600 vistas. La observación carece de edades comparables, retención y controles. Estas cifras ilustran por qué se necesitan snapshots y no forman parte de los fixtures ni de los perfiles automáticos.

## Componentes y límites

```mermaid
flowchart LR
  CL["CLI clips"] --> EX["Exportaciones locales"]
  EX --> IM["Importación B09"]
  TI["Display API oficial"] --> CO["Recolector"]
  IM --> DB["SQLite histórico"]
  CO --> DB
  DB --> AN["Motor estadístico"]
  DB --> UI["CLI y dashboard local"]
  AN --> OL["Analista Ollama opcional"]
  OL --> UI
  UI --> FP["Perfil con aprobación humana"]
  FP --> CL
```

Los modelos y el puerto se definen en `clipper/social/models.py`. Los adaptadores manual y TikTok traducen sus valores a contratos explícitos, con procedencia por observación. SQLite se accede mediante el repositorio y transacciones. El recolector opera por cuenta y plataforma. El dashboard usa HTTP local, HTML del servidor y JavaScript nativo.

`clips.json` incorpora `trazabilidad` de ejecución, huella SHA-256 de la fuente, versión del pipeline, configuración efectiva e información del render. El importador produce una identidad de contenido a partir de la fuente y los límites absolutos, una identidad editorial que depende de copy, gancho y hashtags, y una identidad de versión que incorpora el hash del MP4 y las características editoriales. Un clip puede tener múltiples versiones y publicaciones. Los manifiestos antiguos usan la mejor referencia de fuente disponible. Un archivo lateral huérfano puede importarse con rango desconocido y una identidad local provisional. Mantén juntos manifiesto, informe y MP4 si quieres reconstruir la máxima trazabilidad de archivos antiguos.

Las fechas se guardan en UTC con zona explícita. El dashboard presenta `America/Santiago`. La publicación, la observación, la ejecución del pipeline y la importación se registran por separado.

```mermaid
erDiagram
  PIPELINE_RUN ||--o{ RUN_CLIP : contiene
  CLIP ||--o{ CLIP_VERSION : versiona
  CLIP_VERSION ||--o{ RUN_CLIP : aparece
  CLIP_VERSION |o--o{ PUBLICATION : vincula
  ACCOUNT ||--o{ PUBLICATION : posee
  ACCOUNT ||--o{ ACCOUNT_SNAPSHOT : observa
  PUBLICATION ||--o{ PUBLICATION_SNAPSHOT : observa
  PUBLICATION ||--o{ COLLECTION_JOB : programa
  EXPERIMENT ||--o{ ASSIGNMENT : define
  PUBLICATION ||--o{ ASSIGNMENT : participa
  ACCOUNT ||--o{ FEEDBACK_PROFILE : revisa
```

Las migraciones usan `PRAGMA user_version`, transacciones y claves foráneas. La primera crea dominio, identidades y observaciones, la segunda agrega experimentos y feedback, la tercera registra ventanas perdidas y la cuarta agrega anotaciones. Las observaciones se identifican por entidad, instante UTC y procedencia. Reimportar los mismos valores es idempotente. Un conflicto con valores distintos se reporta explícitamente.

## Instalar y operar en Fedora

Desde un checkout que incluya B09, activa el entorno virtual que ya usas con `clips` y vuelve a instalar el proyecto para registrar el nuevo comando.

```bash
python -m pip install -e .
clips-social --help
clips-social init
clips-social providers
```

Si las dependencias audiovisuales todavía no tienen soporte en tu Python de Fedora, puedes usar un intérprete compatible en otro entorno. Para verificar solo el código social desde el checkout, el módulo se ejecuta con la biblioteca estándar.

```bash
python3 -m clipper.social.cli --db ./demo.sqlite3 init
python3 -m clipper.social.cli --db ./demo.sqlite3 metrics import --file docs/b09/metrics.example.csv
python3 -m clipper.social.cli --db ./demo.sqlite3 dashboard
```

La ruta habitual es `$XDG_DATA_HOME/ai-local-clipping/social/analytics.sqlite3`. Si `XDG_DATA_HOME` está vacío se usa `~/.local/share`. `CLIPS_SOCIAL_DB` o `--db` cambian la ubicación. El dashboard sirve en [127.0.0.1:8765](http://127.0.0.1:8765). Escucha solamente en loopback y valida Host, Origin y un token por proceso para acciones de escritura. Muestra datos ausentes con un guion, permite ordenar columnas, tiene modo claro y oscuro según el sistema y ofrece tablas junto a las curvas. Las credenciales se cargan mediante el CLI y permanecen fuera del navegador.

### Flujo manual

```bash
clips-social import --clips ./clips.json
clips-social import --clips ./clips.run.json
clips-social import --clips ./render/clip_01.json
clips-social account register tiktok demo --name "Cuenta de prueba"
clips-social account status
clips-social publication register --account-id "$cuenta" --publication-id 10001 \
  --published-at '2026-12-01T16:00:00-03:00' --title 'Automatiza una tarea'
clips-social publication suggest --publication-id "$publicacion"
clips-social publication link --publication-id "$publicacion" --clip-id "$version"
clips-social metrics import --file docs/b09/metrics.example.csv
clips-social report --window 24h --group-by topic
clips-social history --publication-id "$publicacion"
clips-social history --account-id "$cuenta" --format csv
clips-social export --window 7d --format csv > comparacion.csv
```

Usa los identificadores devueltos por el CLI. La asociación por URL pública requiere `--url` y `--account-id`. Las coincidencias sugeridas comparan título, descripción, duración y hashtags y usan la fecha conocida para excluir clips posteriores a la publicación. Los candidatos cercanos se informan como ambiguos. El historial de una publicación se conserva, aunque exista una versión editorial posterior. Puedes corregir o completar atributos de análisis con `clips-social annotate --version-id "$version" --file caracteristicas.json`.

Los CSV admiten celdas vacías y los JSON admiten `null`. Cada fila debe incluir el instante real de observación con zona. Para archivos oficiales, usa `--origin official_export --mapping campos.json`. El mapa traduce campo canónico a encabezado del archivo, por ejemplo `{"observed_at":"Exported at","views":"Video views"}`. Conserva una fecha de observación verificable en el archivo. JSON admite `kind: "account"` para métricas de cuenta y una propiedad `metrics` para observaciones anidadas. El ejemplo incluido es sintético.

## TikTok Developers y secretos

La app necesita Login Kit Desktop y acceso a Display API para el usuario autorizado. Registra `http://127.0.0.1:8766/callback` como URI Desktop, o una URI HTTP de loopback con puerto explícito y ruta estática equivalente. Login Kit Web usa URI HTTPS registrada y requeriría un backend propio para el callback. B09 implementa el flujo Desktop oficial de autorización por código con PKCE SHA-256 hexadecimal, state aleatorio y coincidencia exacta del callback.

```mermaid
sequenceDiagram
  actor U as Operador
  participant C as CLI local
  participant T as TikTok
  participant K as Secret Service
  U->>C: Conectar cuenta
  C->>U: Abrir consentimiento
  U->>T: Autorizar scopes
  T-->>C: Callback con código y state
  C->>T: Intercambiar código con verificador
  T-->>C: Tokens y scopes
  C->>K: Guardar credenciales
  C->>T: Consultar perfil autorizado
```

`user.info.basic` y `video.list` habilitan identificación y lectura de videos públicos de la cuenta. Selecciona `--stats` únicamente si tu aplicación tiene aprobado `user.info.stats`. El recolector consulta `/v2/user/info/`, pagina `/v2/video/list/` y agrupa hasta 20 IDs en `/v2/video/query/`. La API entrega vistas, likes, comentarios y compartidos cuando están disponibles. Retención, finalización, tráfico, guardados y seguidores atribuidos a un video quedan desconocidos salvo importación manual autorizada. Las métricas individuales y los permisos pueden variar.

El uso autorizado para histórico local requiere revisar el caso de uso, conservación, exportaciones e interpretación automatizada con los términos y el acuerdo aplicables a la app. Habilita la persistencia únicamente después de comprobarlos. Los términos oficiales exigen eliminar los datos obtenidos por la API al terminar la licencia. Coordina el borrado de SQLite, copias y exportaciones bajo tu control cuando aplique. La aplicación no presume un período universal de retención.

Por defecto se usa `secret-tool` con un Secret Service accesible en tu sesión KDE. Comprueba que tu gestor ofrezca el servicio y pueda desbloquearse al ejecutar el timer. Como alternativa explícita se admite un directorio de archivos de tu usuario con modo 0700 y archivos 0600. Esta alternativa usa permisos del sistema y carece del cifrado propio del gestor de secretos. Usa un volumen local protegido y mantén el directorio fuera del repo, backups de métricas o sincronizaciones genéricas. Configura el client secret mediante la entrada oculta del CLI.

```bash
export CLIPS_TIKTOK_CLIENT_KEY="TU_CLIENT_KEY"
export CLIPS_TIKTOK_REDIRECT_URI="http://127.0.0.1:8766/callback"
clips-social account secret tiktok

# Después de la aprobación del caso de uso y la conservación.
export CLIPS_TIKTOK_APPROVED_USE=1
clips-social account connect tiktok
clips-social sync --platform tiktok
clips-social account status
clips-social jobs --account-id "$cuenta"
```

La renovación usa la expiración entregada y reemplaza el refresh token cuando rota. Las respuestas y errores se registran con categorías y contadores, sin volcar el cuerpo HTTP. Un HTTP 429 admite espera y reintentos acotados en lecturas. OAuth no repite automáticamente intercambios o renovaciones que podrían haber rotado un token. Para desconectar y eliminar la cuenta local de forma explícita, usa `clips-social account disconnect "$cuenta" --purge`. Si revocaste desde TikTok, `--local-only` permite retirar los restos locales. La desconexión elimina los snapshots, publicaciones, asignaciones, recomendaciones y perfiles vinculados a la cuenta en esa base. Los clips importados permanecen disponibles.

Fuentes oficiales consultadas el 11/12/2026.

- [Login Kit Desktop](https://developers.tiktok.com/docs/en/login-kit-desktop) y [Login Kit Web](https://developers.tiktok.com/docs/en/login-kit-web).
- [Ciclo de tokens](https://developers.tiktok.com/docs/en/oauth-user-access-token-management/) y [revocación](https://developers.tiktok.com/docs/en/oauth-revoke-a-user-access-token).
- [Display API](https://developers.tiktok.com/docs/en/display-api-get-started/), [video list](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-list/), [video query](https://developers.tiktok.com/docs/en/tiktok-api-v2-video-query/), [scopes](https://developers.tiktok.com/docs/en/tiktok-api-scopes/) y [límites](https://developers.tiktok.com/docs/en/tiktok-api-v2-rate-limit/).
- [Términos de desarrollador](https://t.tiktok.com/legal/page/global/tik-tok-developer-terms-of-service/en), [guías](https://developers.tiktok.com/docs/en/our-guidelines-developer-guidelines) y [Accounts API](https://business-api.tiktok.com/portal/docs/accounts-api-overview/v1.3).

## Ventanas, seguimiento y backups

```mermaid
flowchart TD
  A["CLI o timer de usuario"] --> B["Bloqueo por cuenta"]
  B --> C["Validar token y permisos"]
  C --> D["Listar publicaciones y consultar IDs pendientes"]
  D --> E["Guardar observación real"]
  E --> F["Actualizar ventanas y última sincronización"]
```

Se registran objetivos a 1, 6, 12, 24, 48, 72, 168, 336 y 720 horas. Una captura cubre como máximo una ventana pendiente por video. Al volver tras una interrupción, las ventanas anteriores quedan perdidas y la captura conserva su hora real. `jobs` muestra el retraso en horas. `sync --scheduled` permite una observación aproximadamente cada hora por cuenta. Los horarios son objetivos y el recolector depende de permisos, disponibilidad, paginación y hora de descubrimiento. `sync` manual permite repetir sin esperar. El informe de cuenta incluye último éxito y próxima ventana pendiente.

Los ejemplos de unidades viven en [systemd](systemd/). La ruta del ejecutable de la unidad supone un entorno virtual en `~/.local/share/ai-local-clipping/venv`. Ajusta `ExecStart` si usas otro. `tiktok.env` debe contener exclusivamente configuración no secreta, con valores como client key, redirect URI, base y autorización del caso de uso. Elige el backend de secretos de tu equipo antes de habilitar la unidad.

```bash
install -d ~/.config/systemd/user
install -m 0644 docs/b09/systemd/clips-social.{service,timer} ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user enable --now clips-social.timer
systemctl --user list-timers clips-social.timer
journalctl --user -u clips-social.service -n 30
```

Ejecuta `clips-social backup ./social-backup.sqlite3` para una copia consistente sin tokens. Para restaurar, detén el timer y cualquier dashboard o sincronización, preserva la base vigente y coloca la copia en una ruta nueva. Inicia con `clips-social --db ./social-backup.sqlite3 init` para verificar y aplicar migraciones. El respaldo conserva datos sociales y debe recibir las mismas restricciones de acceso y eliminación.

## Cálculo y experimentos

- Vistas por hora divide vistas acumuladas por horas desde publicación. El incremento usa dos observaciones de la misma procedencia y divide por el tiempo transcurrido para obtener velocidad incremental. Conserva decrementos que indiquen correcciones del contador.
- Engagement divide la suma de likes, comentarios y compartidos por las vistas. Los tres ratios individuales usan el mismo denominador. Cero vistas o un campo requerido ausente producen `null`. La tasa almacenada es una proporción y la vista la muestra como porcentaje.
- Retención media divide los segundos promedio por la duración y puede superar 1 con repeticiones. Finalización se importa como proporción 0–1. Se conserva por separado una curva importada de intervalos. Display API no suministra estas columnas.
- Crecimiento de seguidores se calcula por procedencia sobre una observación cercana a 7 o 30 días, con tolerancia de 10 %. Informa la antigüedad real y mantiene la atribución a nivel de cuenta.
- La comparación selecciona como máximo una observación por video y procedencia, la más cercana a la ventana solicitada. La tolerancia es 10 %, con piso de 15 minutos y tope de 24 horas. Cohortes separadas por plataforma, cuenta, procedencia y promoción conocida o desconocida. Una observación sin edad verificable no entra en esa comparación.
- Cada indicador muestra n conocido y faltantes. El resumen incluye media, mediana, desviación estándar y MAD cuando corresponden. P10 y P90 se calculan desde n≥10. Desde n≥30 se ofrece un intervalo aproximado de la media bajo supuestos de independencia, útil como referencia descriptiva. Los atípicos se cuentan mediante MAD no nula y permanecen en la muestra. La selección, exposición y ausencia de datos pueden sesgar una comparación.

```bash
clips-social experiment create --file docs/b09/experiment.example.json
clips-social experiment assign "$experimento" --publication-id "$publicacion"
clips-social experiment result "$experimento" --window 24h
clips-social experiment close "$experimento"
```

Ajusta las fechas de ejemplo. El hash estable asigna una variante cuando no se indica una. Las evaluaciones separan procedencias y exposición. Las comparaciones retrospectivas y asignaciones reproducibles por sí solas no constituyen una prueba A/B controlada.

## Analista y perfiles

```bash
clips-social analyze --account-id "$cuenta" --window 24h --model qwen3:8b
clips-social analyze --account-id "$cuenta" --offline
clips-social feedback draft --file mi-perfil.json
clips-social feedback review "$perfil"
clips-social feedback approve "$perfil"
clips-social feedback activate "$perfil"
clips-social feedback export "$perfil" > perfil-activo.json
clips video.mp4 --feedback-profile perfil-activo.json
```

El analista usa agregados acotados, Ollama loopback, un rol `social_analyst`, timeout, presupuesto y esquema de salida. `CLIPS_OLLAMA_SOCIAL_ANALYST_MODEL` configura el modelo. El contrato valida referencias, métricas y tamaños de muestra. Un fallo devuelve el informe determinista. La opción `--telemetry` del comando `analyze` guarda el informe de etapas y consumo sin datos de publicaciones. Mantén la revisión humana de las inferencias cualitativas.

Parte de [feedback.example.json](feedback.example.json) y rellena los IDs, la evidencia y el tamaño real de muestra. Se permiten preferencias tipadas de tema, duración, gancho y CTA. El rango sugerido se intersecta con la configuración del CLI. El historial de aprobación queda en SQLite, la activación se exporta a un archivo explícito y `--revise` crea una nueva versión. `feedback retire` retira el perfil. Un archivo previamente exportado permanece utilizable localmente hasta su expiración y debe retirarse de los comandos que lo referencien. El componente social no altera prompts globales ni prioriza métricas por encima de fidelidad o seguridad. Un perfil puramente editorial no altera los checkpoints de selección ni de Whisper. El cambio de composición visual se registra como recomendación o anotación y se aplica mediante las opciones visuales existentes.

## Verificar

```bash
python3 -m unittest discover -s tests -v
python3 -m unittest discover -s tests/integration -v
```

La entrega pasó 170 pruebas unitarias y 2 de integración. Se construyó el wheel sin acceso a Internet y se verificó que el comando instalado importa el CSV de muestra y exporta la ventana de 24 horas. También se comprobó la sintaxis del paquete con la gramática de Python 3.10.

Las pruebas de la API usan transporte HTTP simulado y valores sintéticos. La validación real es opcional y separada. Con app aprobada, inicia sesión en una cuenta propia autorizada, confirma los scopes, ejecuta una sincronización, verifica la procedencia de los datos en el historial, prueba una renovación cuando venza el token y revoca la autorización al terminar. Evita copiar credenciales, URLs de callback u observaciones privadas al repositorio.
