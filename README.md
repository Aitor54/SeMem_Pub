# Segunda Memoria (SeMem)

**Segunda Memoria reúne tus compromisos en un solo apartado de Tareas.** La idea es que puedas abrir esa lista y saber qué queda por hacer, aunque el encargo empezara en una llamada, continuara por correo o Microsoft Teams y se confirmara por WhatsApp. Tú sigues el asunto sin tener que recordar por qué canal llegó cada novedad.

Por ejemplo, Clara dice en una llamada «te enviaré el presupuesto». SeMem crea la tarea **Enviar el presupuesto**. Si más tarde Clara confirma «ya lo he enviado», SeMem reconoce que habla del mismo encargo y añade la confirmación a la tarea existente. Si además promete «mañana te mando los planos», eso sí es **una tarea nueva**. Cada compromiso o avance queda vinculado al fragmento de la conversación que lo respalda.

**Qué puedes usar hoy.** SeMem revisa grabaciones de llamadas y de reuniones captadas con **PLAUD**, correos IMAP y mensajes y notas de voz de WhatsApp (incluidas varias cuentas). Todos alimentan la misma lista de tareas. Desde cada tarea puedes abrir el audio, correo o mensaje que dio origen al compromiso o a su actualización.

**Microsoft Teams.** Puedes incorporar chats, publicaciones y respuestas de canales y reuniones del calendario a las que tenga acceso tu cuenta. SeMem lee las transcripciones disponibles y procesa grabaciones accesibles con Whisper local. Si un chat abre un encargo y más tarde se confirma en una reunión, ambos pueden aportar evidencia a la misma tarea. [Conectar Microsoft Teams](prototipo/TEAMS.txt)

**[Descargar para Windows 11 (ZIP para Windows x64)](https://github.com/Aitor54/SeMem_Pub/releases/download/v0.6.0/SeMem_Pub-0.6.0-Windows-x64.zip)** · **[Descargar para Android (APK)](https://github.com/Aitor54/SeMem_Pub/releases/download/v0.6.0/SeMem-Publica-Android.apk)** · [Notas del prototipo 0.6.0](https://github.com/Aitor54/SeMem_Pub/releases/tag/v0.6.0)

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

## Dónde están tus datos

El PC ejecuta **Whisper** para transcribir y **Qwen2.5** para resumir, responder y revisar compromisos. Los modelos vienen en el ZIP y funcionan en la CPU sin conexión ni clave de API. Los audios y la base de datos se guardan en la carpeta que elijas. Si activas la sincronización con Google Drive o la conexión a PLAUD, también intervienen esos servicios.

Puedes empezar con un archivo local. Se admiten **WAV, M4A, MP3, AAC, FLAC, OGG y OPUS**, hasta **64 MB y 60 minutos** por grabación. Para recoger archivos automáticamente, abre **Fuentes automáticas** y elige una carpeta del PC o configura una carpeta de Drive con `Configurar-Drive.cmd`.

## Incorporar grabaciones de PLAUD

En la app Android, elige la carpeta de llamadas y conecta Google Drive. Pulsa **Conectar PLAUD**, autoriza la cuenta y selecciona **Activar subidas nuevas**. El teléfono recoge las grabaciones nuevas de PLAUD y las copia a Drive. En **Fuentes automáticas** de Windows, selecciona `semem:SeMem_Pub - Audios`. Con SeMem abierto, el PC importa los audios, los transcribe y revisa sus compromisos junto a los de correo y WhatsApp. Si ya tienes un audio exportado de PLAUD, también puedes usar **Importar y transcribir** directamente. [Guía de Android](android/README.md)

## Conectar correo, WhatsApp y Teams

Tras instalar, abre **SeMem - Configurar canales** desde Inicio de Windows. Elige un nombre para cada cuenta y cuántos días de historial quieres incorporar.

- **Correo.** Introduce servidor IMAP, dirección y credencial de aplicación. Selecciona las carpetas que quieras revisar, incluidas las de enviados. El conector consulta por TLS en modo lectura y conserva la contraseña cifrada para tu usuario de Windows. En Gmail, la disponibilidad de contraseñas de aplicación depende de la configuración de tu cuenta. [Ayuda de Google](https://support.google.com/accounts/answer/185833)
- **WhatsApp.** Elige vincular una cuenta y escanea el QR desde **Dispositivos vinculados** en el teléfono. Puedes repetirlo para otra cuenta. Se incorporan textos enviados y recibidos, notas de voz y pies de foto disponibles en la sincronización del dispositivo vinculado. El historial que entrega el teléfono puede ser parcial. [Conector wacli](https://github.com/openclaw/wacli)
- **Teams.** Elige **T**, introduce los identificadores de tu registro de aplicación de Microsoft Entra e inicia sesión en Microsoft con tu cuenta de trabajo o estudios. El asistente usa permisos delegados de lectura. [Pasos y permisos](prototipo/TEAMS.txt)
- **En la web.** Abre **Correo, WhatsApp y Teams** para revisar el estado de cada cuenta y sus mensajes. En **Tareas** verás el canal, la cuenta y la cita de cada compromiso o avance. Para interrumpir una fuente, puedes pausarla desde el asistente de Windows.

## Android y acceso desde el móvil

El APK requiere **Android 10 o superior** y también está incluido en el ZIP de Windows. Para sincronizar con Drive, selecciona la carpeta de llamadas en Android y configura `semem:SeMem_Pub - Audios` en el PC. Para consultar la web, marca **Acceder desde mi móvil con Tailscale** durante la instalación de Windows. [Guía de Android, Xiaomi y PLAUD](android/README.md) · [Configurar Tailscale en el PC y el móvil](prototipo/ACCESO-MOVIL.txt)

## Estado y desarrollo

**0.6.0 es un prototipo.** Se ha probado en Windows 11 sin elevar permisos, con audios ficticios y Drive simulado, incluida la actualización de una tarea con una segunda llamada. La prueba de canales emplea un servidor IMAP TLS de prueba y un índice de WhatsApp ficticio. La prueba de Teams usa respuestas ficticias de Microsoft Graph, una transcripción VTT y una grabación MP4 sintética. En cada tarea también puedes guardar una nota para revisión local. La vinculación con cuentas reales requiere autorización de sus titulares. El APK está compilado y firmado para pruebas. Queda por verificar el recorrido completo en un Xiaomi físico y el acceso desde el móvil tras un reinicio real del PC.

El [código del prototipo y sus pruebas](prototipo/) y el [código de Android](android/) están en este repositorio. Para construir el ZIP en Windows ejecuta `python -B prototipo/empaquetar.py` con una voz española de Windows, el runtime de Visual C++ y rclone disponibles. Para ejecutar la prueba del instalador usa `python -X utf8 -B prototipo/verificar.py` con Playwright y Edge. [Motor whisper.cpp](https://github.com/ggml-org/whisper.cpp) · [Modelo Qwen2.5](https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF)
