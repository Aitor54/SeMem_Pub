# Segunda Memoria (SeMem)

**Segunda Memoria reúne tus compromisos en un solo apartado de Tareas.** La idea es que puedas abrir esa lista y saber qué queda por hacer, aunque el encargo empezara en una llamada, continuara por correo o Microsoft Teams y se confirmara por WhatsApp. Tú sigues el asunto sin tener que recordar por qué canal llegó cada novedad.

Por ejemplo, Clara dice en una llamada «te enviaré el presupuesto». SeMem crea la tarea **Enviar el presupuesto**. Si más tarde Clara confirma «ya lo he enviado», SeMem reconoce que habla del mismo encargo y añade la confirmación a la tarea existente. Si además promete «mañana te mando los planos», eso sí es **una tarea nueva**. Cada compromiso o avance queda vinculado al fragmento de la conversación que lo respalda.

**Qué puedes usar hoy.** SeMem revisa grabaciones de llamadas y de reuniones captadas con **PLAUD**, correos IMAP y mensajes y notas de voz de WhatsApp (incluidas varias cuentas). Todos alimentan la misma lista de tareas. Desde cada tarea puedes abrir el audio, correo o mensaje que dio origen al compromiso o a su actualización.

**Microsoft Teams.** Puedes incorporar chats, publicaciones y respuestas de canales y reuniones del calendario a las que tenga acceso tu cuenta. SeMem lee las transcripciones disponibles y procesa grabaciones accesibles con Whisper local. Si un chat abre un encargo y más tarde se confirma en una reunión, ambos pueden aportar evidencia a la misma tarea. [Conectar Microsoft Teams](prototipo/TEAMS.txt)

**[Descargar para Windows 11 (ZIP para Windows x64)](https://github.com/Aitor54/SeMem_Pub/releases/download/v0.10.0/SeMem_Pub-0.10.0-Windows-x64.zip)** · **[Descargar para Android (APK)](https://github.com/Aitor54/SeMem_Pub/releases/download/v0.10.0/SeMem-Publica-Android.apk)** · [Notas del prototipo 0.10.0](https://github.com/Aitor54/SeMem_Pub/releases/tag/v0.10.0)

## Cómo te ayuda en el día a día

| Cuando necesitas… | Qué puedes hacer en SeMem |
| --- | --- |
| Saber qué quedó pendiente | Abre **Tareas** para ver los compromisos detectados y la cita de la grabación, correo o mensaje en que se acordaron. |
| Seguir un asunto entre conversaciones | Cuando llega otra grabación, correo o mensaje, SeMem revisa si aporta un avance o una confirmación sobre una tarea existente y conserva la nueva evidencia. |
| Recordar una conversación larga | Lee el resumen y abre la transcripción completa o reproduce el audio para recuperar el contexto. |
| Recuperar un dato concreto | Haz una pregunta sobre la grabación. La respuesta incluye el fragmento que la respalda. Si el dato no consta, la aplicación te lo indica. |
| Incorporar llamadas sin importar cada archivo a mano | La aplicación Android puede vigilar una carpeta del Xiaomi y enviar grabaciones nuevas a tu Google Drive. Admite también una cuenta opcional de PLAUD y muestra un historial de subidas y problemas. El PC procesa los audios que encuentra en la carpeta configurada. |
| Consultarlo fuera de casa o de la oficina | Activa el acceso privado con Tailscale para abrir la misma web desde el móvil mientras el PC está encendido y SeMem está en marcha. |

## Pruébalo con una llamada ficticia

1. Extrae el ZIP de Windows y abre **Instalar.cmd** como usuario habitual. Deja marcada la opción de ofrecer la grabación de ejemplo.
2. En la web, pulsa **Transcribir grabación ficticia**. Cuando aparezca el resumen del *Taller Luna*, pregunta **«¿De cuánto es el presupuesto?»**. En el audio, Clara acuerda enviar un presupuesto de **120 euros**.
3. Abre **Tareas**. Podrás ver el compromiso de Clara y la frase que lo originó. Para probarlo con otro audio, pulsa **Importar y transcribir**.

![Ficha de la llamada ficticia del Taller Luna con la transcripción, el resumen y la respuesta a la pregunta sobre el presupuesto.](docs/grabacion-de-ejemplo.png)

## Fichas personales, laborales y revisiones desde el chat

En **Correo, WhatsApp y Teams**, elige el ámbito de cada cuenta. Las próximas entradas de esa cuenta irán a **Personal** o **Laboral**. Para fuentes mixtas deja **Sin clasificar**: la IA intentará clasificar el encargo y podrás corregirlo. En **Tareas** filtra por ámbito y estado. Una confirmación con evidencia puede cerrar la ficha. Puedes corregir el estado manualmente; una noticia anterior conserva su cita y respeta la decisión posterior. Las fichas de versiones anteriores se conservan y puedes asignarles ámbito.

Desde **Chat y revisiones**, pregunta por el archivo o pide una revisión puntual de cinco minutos, una hora o integral. La revisión solicita la recogida de las cuentas activas, procesa el material disponible y deja el resultado y los enlaces en el historial. Guardar una nota nueva también solicita una revisión corta. Actualiza la página para ver el resultado. Una petición repetida desde el mismo formulario conserva su identificador.

**Google Tasks.** Puedes consultar todas tus listas, previsualizar la publicación de una ficha y confirmar su creación o actualización. **Linux/GX10.** Se incluye un instalador nativo para un servidor Linux x86-64 o ARM64 con copias y restauración. [Instrucciones de Google Tasks y despliegue Linux](servidor-linux/README.md)

## Fichas con varios pendientes y dudas de la IA

En **Tareas → Crear ficha**, escribe la situación y un pendiente por línea. Si llega «ya envié el presupuesto, pero todavía faltan los planos», puedes ver el presupuesto cerrado y los planos abiertos dentro de la misma ficha. En **Por aclarar**, la aplicación muestra la cita y la fuente cuando hay varios encargos posibles. Puedes elegir qué pendiente actualizar, añadir un pendiente a una ficha, crear otra o descartar la propuesta. Cada respuesta se aplica una sola vez.

En la grabación, **Qué cambió en las fichas** muestra las decisiones y enlaza cada cita con el minuto del audio cuando se puede identificar de forma unívoca. Al importar puedes indicar cuándo se grabó. La recogida automática conserva la fecha del archivo. Para una llamada entre dos personas puedes indicar el contacto y confirmar tu voz en **Hablantes**. Las voces sin atribución suficiente quedan sin identificar.

La ficha presenta **Estado y notas**, **Situación y pendientes**, el ticket Jira vinculado, la evolución y el historial de cambios. Las **Postpuestas** admiten una fecha opcional y aparecen por orden de revisión, con las que no tienen fecha al final. Puedes archivar una ficha. Para fusionar fichas, vincular una llamada o retirar una entrada de la cronología, guarda la petición en una nota y confirma la selección.

Guarda «Recuérdame mañana a las 19:00 que revise los planos» para programar un aviso. Se admiten fechas ISO, fechas en español y expresiones como «el segundo día laborable de marzo de 2027». Configura los festivos de tu localidad en **Calendario laboral**; los días laborables excluyen fines de semana y festivos configurados. La hora por defecto es **09:00**, en la hora local del servidor. Una petición sin fecha reconocible queda por aclarar. En Android, **Activar recepción rápida** mantiene un servicio visible que consulta el servidor cada 15 segundos mientras Android permite su ejecución. Al detenerlo se conserva la sincronización periódica.

**Chat y revisiones** permite separar conversaciones por hilo. Una pregunta de seguimiento usa el contexto de su hilo. **Preparar un plan para confirmar** espera tu confirmación antes de recoger fuentes. La **revisión integral** incluye las incidencias abiertas que tienes asignadas en Jira Cloud, los eventos de los próximos 30 días de los calendarios autorizados y el estado de Google Tasks en todas tus listas. Una incidencia de una fuente queda reflejada en el resultado. Puedes optar por revisar una cuenta de correo una vez por hora, los días laborables de lunes a viernes de 07 a 18 según el servidor, o lanzar una revisión manual.

Para activar Jira y Calendar desde el directorio extraído de Windows, ejecuta:

```powershell
.\payload\runtime\python.exe .\payload\revision_externa.py --jira
.\payload\runtime\python.exe .\payload\revision_externa.py --calendar C:\ruta\cliente-escritorio.json
```

Habilita Calendar API en tu propio proyecto de Google. En Linux usa el Python del entorno y el script del directorio app. Consulta la guía de Google Tasks para autorizarlo por separado. La revisión consulta las cuentas con sus propias credenciales y mantiene en la ficha el estado remoto de las tareas vinculadas. **Búsqueda literal** encuentra referencias exactas en todo el archivo y abre su fuente. **Buscar por significado** sigue disponible para paráfrasis.

En **Avisos móviles** puedes activar la comprobación de la rama pública cada minuto. El móvil recibe un aviso por el último cambio observado, con enlace al commit. Para colaboradores que quieran automatizar la publicación de código técnico desde su propio checkout existe una cola optativa: revisa el contenido y autor del commit y ejecuta `python publicar_revisado.py --aprobar-commit SHA_COMPLETO`. Un programador local puede ejecutar después `python publicar_revisado.py` desde ese checkout cada minuto. Requiere Git, Gitleaks y autorización para escribir en el destino. Solo admite un commit técnico aprobado sobre el main público vigente. Ninguna tarea de publicación se instala al instalar SeMem.

## Encontrar un asunto y reconocer quién habló

Abre **Buscar por significado** y pregunta con tus palabras. SeMem compara la consulta con fragmentos de transcripciones, mensajes, tareas y sus notas mediante E5 multilingüe. Los resultados muestran la cita y abren su fuente. El primer uso calcula el índice en el PC; las consultas posteriores reutilizan los vectores y actualizan los textos modificados.

En la ficha de una grabación abre **Ver turnos e identificar hablantes**. Las nuevas grabaciones se separan automáticamente en turnos con su intervalo de tiempo y su texto. Puedes analizar también las anteriores. Escucha un turno y escribe el nombre para confirmarlo. En otras grabaciones SeMem puede sugerir ese nombre si la voz coincide suficientemente con una referencia local. Comprueba los turnos cortos y los solapamientos: las separaciones y las coincidencias pueden ser incorrectas. Dejar vacío el nombre y guardarlo retira esa referencia.

## Recibir avisos y recordatorios en Android

1. Activa Tailscale en el servidor y en el móvil. En la web abre **Avisos móviles** y genera un código de un solo uso.
2. En la app Android introduce la dirección privada, pulsa **Activar avisos y recordatorios**, concede permiso para notificar e introduce el código. A partir del enlace recibirás avisos de resúmenes nuevos. Puedes retirar el acceso de un móvil desde la web.
3. En **Tareas** elige la fecha y hora del recordatorio (hora local del servidor). Android sincroniza aproximadamente cada 15 minutos según red y batería. **Comprobar avisos ahora** recoge cambios antes. Una vez recibido, el teléfono programa el recordatorio localmente y lo conserva tras reiniciar, incluso sin red. Para avisos a una hora concreta, habilita **Permitir alarmas exactas**. Si cancelas un recordatorio en la web, el móvil recoge la cancelación en la próxima sincronización.

## Servidor siempre encendido, copias y restauración

Instala SeMem en un equipo Windows x64 dedicado para que el archivo siga disponible cuando tu PC habitual esté apagado. El paquete incluye **Servidor.ps1** para arrancar sin navegador, configurar el inicio con Windows y generar o restaurar copias. Elige otro disco o un recurso de red para las copias diarias. Cada copia conserva la base SQLite con sus audios y la aplicación verifica su integridad y SHA-256 antes de restaurar. Las sesiones de proveedores externos y las credenciales de Windows se autorizan por separado. [Guía del servidor y recuperación](prototipo/SERVIDOR.txt)

## Dónde están tus datos

El PC ejecuta **Whisper** para transcribir y **Qwen2.5** para resumir, responder y revisar compromisos. Los modelos vienen en el ZIP y funcionan en la CPU sin conexión ni clave de API. Los audios, los vectores de búsqueda, las referencias de voz y los nombres confirmados se guardan en la base de datos de la carpeta que elijas y en sus copias. El acceso móvil usa HTTPS privado y un token por teléfono para los avisos. Si activas la sincronización con Google Drive o la conexión a PLAUD, también intervienen esos servicios.

Puedes empezar con un archivo local. Se admiten **WAV, M4A, MP3, AAC, FLAC, OGG y OPUS**, hasta **64 MB y 60 minutos** por grabación. Para recoger archivos automáticamente, abre **Fuentes automáticas** y elige una carpeta del PC o configura una carpeta de Drive con `Configurar-Drive.cmd`.

## Incorporar grabaciones de PLAUD

En la app Android, elige la carpeta de llamadas y conecta Google Drive. Pulsa **Conectar PLAUD**, autoriza la cuenta y selecciona **Activar subidas nuevas**. El teléfono recoge las grabaciones nuevas de PLAUD y las copia a Drive. En **Fuentes automáticas** de Windows, selecciona `semem:SeMem_Pub - Audios`. Con SeMem abierto, el PC importa los audios, los transcribe y revisa sus compromisos junto a los de correo y WhatsApp. Si ya tienes un audio exportado de PLAUD, también puedes usar **Importar y transcribir** directamente. [Guía de Android](android/README.md)

## Organizar Gmail

SeMem revisa Recibidos, Enviados y correo ya archivado por conversación. El primer recorrido cubre 30 días. Los siguientes retoman el último corte confirmado con 30 minutos de solape. Excluye borradores, spam y papelera. Las etiquetas temáticas conviven con **Pendiente de mí**, **En espera (de otros)** y **Trabajos finalizados**. Respeta las etiquetas y estados que hayas puesto manualmente. Un acuse, una orden recibida, una entrega parcial o una alarma recuperada no cierran un trabajo.

Activa Gmail API en tu propio proyecto de Google Cloud y crea un cliente OAuth de tipo aplicación de escritorio. Extrae el ZIP y ejecuta estos comandos desde esa carpeta. Sustituye el ejemplo por la cuenta que deseas organizar.

```powershell
.\payload\runtime\python.exe .\payload\gmail_organizar.py --cuenta persona@example.invalid --autorizar C:\ruta\cliente-escritorio.json
.\payload\runtime\python.exe .\payload\gmail_organizar.py --cuenta persona@example.invalid
.\payload\runtime\python.exe .\payload\gmail_organizar.py --cuenta persona@example.invalid --aplicar
```

Para incluir el archivo, añade **--archivar** tanto en la vista previa como al aplicar. Para volver a revisar los últimos 30 días después de cambiar de modalidad, añade **--dias 30**. Solo se retira la etiqueta Recibidos de resoluciones explícitas o avisos rutinarios sin acción. Los correos sin leer, destacados, importantes, dudosos o pendientes siguen en Recibidos. El historial de la conversación y sus demás etiquetas se conservan. SeMem comprueba la cuenta autenticada, relee cada hilo antes de cambiarlo y verifica los cambios antes de guardar el corte. Si la pasada queda incompleta, conserva el corte previo. En Linux usa el Python del entorno virtual y el script del directorio app.

## Conectar correo, WhatsApp y Teams

Tras instalar, abre **SeMem - Configurar canales** desde Inicio de Windows. Elige un nombre para cada cuenta y cuántos días de historial quieres incorporar.

- **Correo.** Introduce servidor IMAP, dirección y credencial de aplicación. Selecciona las carpetas que quieras revisar, incluidas las de enviados. El conector consulta por TLS en modo lectura y conserva la contraseña cifrada para tu usuario de Windows. En Gmail, la disponibilidad de contraseñas de aplicación depende de la configuración de tu cuenta. [Ayuda de Google](https://support.google.com/accounts/answer/185833)
- **WhatsApp.** Elige vincular una cuenta y escanea el QR desde **Dispositivos vinculados** en el teléfono. Puedes repetirlo para otra cuenta. Se incorporan textos enviados y recibidos, notas de voz y pies de foto disponibles en la sincronización del dispositivo vinculado. El historial que entrega el teléfono puede ser parcial. [Conector wacli](https://github.com/openclaw/wacli)
- **Teams.** Elige **T**, introduce los identificadores de tu registro de aplicación de Microsoft Entra e inicia sesión en Microsoft con tu cuenta de trabajo o estudios. El asistente usa permisos delegados de lectura. [Pasos y permisos](prototipo/TEAMS.txt)
- **En la web.** Abre **Correo, WhatsApp y Teams** para revisar el estado de cada cuenta y sus mensajes. En **Tareas** verás el canal, la cuenta y la cita de cada compromiso o avance. Para interrumpir una fuente, puedes pausarla desde el asistente de Windows.

## Android y acceso desde el móvil

El APK requiere **Android 10 o superior** y también está incluido en el ZIP de Windows. Para sincronizar con Drive, selecciona la carpeta de llamadas en Android y configura `semem:SeMem_Pub - Audios` en el PC. Para consultar la web, marca **Acceder desde mi móvil con Tailscale** durante la instalación de Windows. [Guía de Android, Xiaomi y PLAUD](android/README.md) · [Configurar Tailscale en el PC y el móvil](prototipo/ACCESO-MOVIL.txt)

## Estado y desarrollo

**0.10.0 es un prototipo.** Se ha probado en Windows 11 sin elevar permisos, con audios ficticios y Drive simulado, incluida la actualización de una tarea con una segunda llamada. La prueba de canales emplea un servidor IMAP TLS de prueba y un índice de WhatsApp ficticio. La prueba de Teams usa respuestas ficticias de Microsoft Graph, una transcripción VTT y una grabación MP4 sintética. En cada tarea también puedes guardar una nota para revisión local. La vinculación con cuentas reales requiere autorización de sus titulares. Se han probado la búsqueda y la identificación con datos sintéticos, la entrega de avisos y recordatorios en un emulador Android y la restauración en un segundo perfil aislado. El APK está firmado para pruebas. Queda por verificar el recorrido completo en un Xiaomi físico y el acceso desde el móvil tras un reinicio real del PC.

El [código del prototipo y sus pruebas](prototipo/) y el [código de Android](android/) están en este repositorio. Para construir el ZIP en Windows ejecuta `python -B prototipo/empaquetar.py` con una voz española de Windows, el runtime de Visual C++ y rclone disponibles. Para ejecutar la prueba del instalador usa `python -X utf8 -B prototipo/verificar.py` con Playwright y Edge. [Motor whisper.cpp](https://github.com/ggml-org/whisper.cpp) · [Modelo Qwen2.5](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF)
