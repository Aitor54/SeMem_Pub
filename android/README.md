# Aplicación Android de SeMem Pública

El APK de desarrollo se genera en `dist/SeMem-Publica-Android.apk`. Requiere Android 10 o superior. Su identificador es `es.semem.publica`. Puede coexistir con la aplicación personal.

## Configurar un Xiaomi de prueba

1. Instala el APK desde Archivos. Si Android lo pide, concede a Archivos permiso para instalar esta aplicación.
2. En **Elegir carpeta de llamadas**, selecciona una carpeta dedicada con audios ficticios. Para uso habitual se puede elegir la carpeta del grabador de llamadas. En algunos Xiaomi es `MIUI/sound_recorder/call_rec`.
3. Pulsa **Conectar Google Drive** y elige una cuenta de prueba. PLAUD es opcional y utiliza su propia autorización. Para que Google acepte la aplicación, habilita Drive API en tu proyecto Google Cloud y registra un cliente OAuth de Android con el paquete y la huella SHA-1 del certificado que haya firmado tu APK. En modo de pruebas añade la cuenta como usuario de prueba.
4. **Probar con la pantalla bloqueada** sube la última llamada elegible y, si está conectado, un audio de PLAUD a `SeMem_Pub - Prueba`. La llamada debe llevar al menos dos minutos guardada. El registro indica si se completó toda la transferencia con la pantalla bloqueada y si Drive confirmó su huella MD5.
5. **Activar subidas nuevas** vigila las grabaciones desde la primera activación y las envía a `SeMem_Pub - Audios`. Android programa el trabajo cada 15 minutos y puede aplazarlo por batería o conectividad. En Xiaomi permite el inicio automático y, si el sistema aplaza el trabajo en segundo plano, revisa el ahorro de batería de la aplicación.
6. En Windows autoriza el remoto `semem` en la misma cuenta de prueba y selecciona `semem:SeMem_Pub - Audios` en **Fuentes automáticas**. Para el piloto selecciona `semem:SeMem_Pub - Prueba` cuando el teléfono haya creado esa carpeta.
7. Para abrir las fichas y tareas desde el móvil, conecta Tailscale y pega en la app la dirección que muestra el asistente de Windows. [Guía de acceso privado](../prototipo/ACCESO-MOVIL.txt)

## Compilar en Windows

Instala JDK 17, Android SDK Platform 34 y Build Tools 34.0.0. Ejecuta desde la raíz:

```powershell
.\android\compilar.ps1 -Jdk $env:JAVA_HOME -AndroidSdk $env:ANDROID_SDK_ROOT
```

El script firma y verifica un APK de desarrollo. Genera una clave independiente en el perfil local del compilador, protegida con DPAPI. Conserva esa clave para instalar actualizaciones con la misma firma. Para consultar la huella del certificado utiliza `apksigner verify --print-certs dist/SeMem-Publica-Android.apk`.

## Avisos de resúmenes y alarmas de tareas

Abre **Avisos móviles** en la web y genera un código que caduca en diez minutos. Con Tailscale conectado, escribe la URL privada en la aplicación, pulsa **Activar avisos y recordatorios**, permite las notificaciones y escribe el código. En Android 12 o superior puedes permitir alarmas exactas; sin ese permiso Android puede retrasar la entrega. **Comprobar avisos ahora** sincroniza la agenda inmediatamente. Los recordatorios ya sincronizados funcionan sin red. Pulsa una notificación para abrir su fuente o su tarea. La web permite cancelar recordatorios y retirar el acceso de cada teléfono.
