# SeMem_Pub

## Prototipo de Windows

Extrae el [instalador 0.4.0 para Windows x64](https://github.com/Aitor54/SeMem_Pub/releases/download/v0.4.0/SeMem_Pub-0.4.0-Windows-x64.zip) y ejecuta `Instalar.cmd` como usuario habitual. Abre Segunda Memoria desde Inicio. Cada transcripción completa se analiza en el PC con Qwen2.5. La ficha muestra el resumen y permite preguntar sobre la llamada. En Tareas puedes consultar los compromisos y las citas de las llamadas relacionadas.

En Fuentes automáticas puedes activar una carpeta de entrada. Para Drive, ejecuta `Configurar-Drive.cmd` tras instalar, crea la conexión de tipo Google Drive llamada `semem`, autoriza tu cuenta y elige una carpeta dedicada, por ejemplo `semem:Llamadas`. La aplicación lee las grabaciones de esa carpeta y sube las nuevas de la carpeta de entrada si ambas están activadas. El procesamiento requiere que el PC esté encendido con Segunda Memoria abierta.

El [APK de Android](dist/SeMem-Publica-Android.apk) también viene dentro del ZIP de Windows. La [aplicación Android de SeMem Pública](android/README.md) permite seleccionar la carpeta de llamadas del Xiaomi, conectar Drive y opcionalmente PLAUD, revisar el historial de subidas y abrir la web privada. En Windows configura el remoto `semem:SeMem_Pub - Audios`. El instalador ofrece **Acceder desde mi móvil con Tailscale**. Después, abre **SeMem - Configurar acceso móvil** en Inicio. [Guía para PC y Xiaomi](prototipo/ACCESO-MOVIL.txt)

Admite WAV, M4A, MP3, AAC, FLAC, OGG y OPUS de hasta 64 MB y 60 minutos por archivo. El modelo Whisper base multilingüe cuantizado se ejecuta en la CPU y va incluido. Los audios y las transcripciones se guardan en la carpeta elegida. La búsqueda funciona sobre el texto guardado. [Motor whisper.cpp](https://github.com/ggml-org/whisper.cpp/releases/tag/b5907) · [Modelo de transcripción](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-base-q5_1.bin)

La prueba en Windows 11 utiliza un proceso sin elevar, carpetas de perfil aisladas y datos ficticios. El código y la prueba están en [prototipo](prototipo/). En Windows, `python -B .\prototipo\empaquetar.py` construye el ZIP con una voz de Windows en español y el runtime de Visual C++ de la máquina de compilación. `python -X utf8 -B .\prototipo\verificar.py` ejecuta la prueba con Playwright y Edge.
