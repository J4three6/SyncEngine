# SyncEngine

Sincronizador de libros de texto con audiolibros. Genera un archivo .json para ser leído por [**AudiobookShelf-windows-QOL-Fork**](https://github.com/J4three6/AudiobookShelf-windows-QOL-Fork)

## Uso en Windows

1. Instala Python 3.12 y agrega FFmpeg y ffprobe al PATH.
2. Ejecuta **instalar.bat** para crear el entorno virtual.
3. Ejecuta **iniciar.bat**, añade los EPUB y sus audios, elige CPU o una GPU NVIDIA disponible y pulsa **Sincronizar**.

Puedes arrastrar varios archivos desde el Explorador. La app vincula EPUB y audio por título, permite corregir las parejas manualmente y muestra la cola, el progreso y el tiempo restante. El procesamiento usa Whisper base con detección automática del idioma. La interfaz está disponible en español e inglés e incluye pausa, modo oscuro y vista ultracompacta.

El JSON se guarda junto al EPUB. Si indicas un nombre de narración, puede generarse un JSON con un sufijo para distinguir esa versión. La opción de crear un M4B a partir de un MP3 usa los capítulos alineados del EPUB.

## Licencia

[GNU General Public License v3.0](LICENSE).
