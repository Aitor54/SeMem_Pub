# Servidor Linux y Google Tasks

El instalador usa Python 3.12 o 3.13, venv, pip, git, CMake, un compilador C++17, curl, las cabeceras de libcurl, tar y rclone. Los motores se compilan para la CPU local. Elige un usuario dedicado. En ARM64 usa una distribución con paquetes Python compatibles, como Ubuntu 24.04. Descarga el ZIP público de Windows **0.7.0** para reutilizar los modelos con una huella conocida. Los ejecutables de Windows no se usan en Linux.

Desde el repositorio:

```bash
bash servidor-linux/instalar.sh "$HOME/semem-0.8" "$HOME/Descargas/SeMem_Pub-0.7.0-Windows-x64.zip"
"$HOME/semem-0.8/iniciar" /mnt/copias/semem
```

La web escucha en el puerto local 18745. Para el arranque automático, ajusta las dos rutas de ExecStart en servidor-linux/semem.service, copia el archivo a ~/.config/systemd/user/ y ejecuta `systemctl --user daemon-reload` y `systemctl --user enable --now semem.service`. Para arrancar antes del inicio de sesión, habilita lingering para la cuenta dedicada con `loginctl enable-linger USUARIO`. Para acceso móvil usa Tailscale Serve HTTPS en 8443 hacia http://127.0.0.1:18745. En el config.json activa `"mobile": true` y guarda el nombre DNS privado como cadena JSON en mobile.json junto a config.json.

El lanzador crea la configuración en ~/.config/SeMem_Pub y los datos en ~/.local/share/SeMem_Pub por defecto. Las credenciales de Linux se almacenan en archivos privados del usuario (permisos 0600). Protege la cuenta y el disco. El directorio de copias debe ser escribible por esa cuenta. Para configurar correo, Teams o WhatsApp ejecuta `PATH="$HOME/semem-0.8/bin:$PATH" "$HOME/semem-0.8/venv/bin/python" "$HOME/semem-0.8/app/configurar_canales.py"`. Para Drive crea la conexión `semem` con `rclone config --config ~/.local/share/SeMem_Pub/rclone.conf`. Elige su carpeta desde Fuentes en la web.

Para restaurar, detén la instancia y ejecuta:

```bash
"$HOME/semem-0.8/venv/bin/python" "$HOME/semem-0.8/app/servidor.py" restaurar --config "$HOME/.config/SeMem_Pub/config.json" --copia /mnt/copias/semem/CARPETA --destino /mnt/copias/semem
```

## Publicar una ficha en Google Tasks

Habilita Google Tasks API en tu propio proyecto de Google Cloud y crea un cliente OAuth de tipo aplicación de escritorio. Descarga el JSON localmente. Desde el ZIP público extraído en Windows:

```powershell
.\payload\runtime\python.exe .\payload\google_tasks.py --autorizar C:\ruta\cliente.json
.\payload\runtime\python.exe .\payload\google_tasks.py --listas
.\payload\runtime\python.exe .\payload\google_tasks.py --ficha 1 --lista ID_DE_LISTA
.\payload\runtime\python.exe .\payload\google_tasks.py --ficha 1 --lista ID_DE_LISTA --aplicar
```

En Linux usa el Python del entorno y el archivo app/google_tasks.py. La autorización abre el navegador de esa máquina. Puedes ver el número de la ficha en el enlace de Tareas del chat. El comando comprueba todas las listas antes de publicar, exige resolver títulos ambiguos y lee de vuelta el estado de la ficha. Una ficha cerrada se publica como completada. Los cambios se publican desde SeMem al ejecutar el comando. [Google Tasks API](https://developers.google.com/workspace/tasks/reference/rest/v1/tasks/insert)
