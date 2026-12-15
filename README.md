# Factory Editor

Plugin de Claude Code para editar videos en tu propio computador siguiendo los estilos de edición de Factory:
corta silencios, muletillas y tomas repetidas, pone subtítulos con estilo, da color con un LUT, hace zooms y
reencuadra a 9:16. Entrega un `final.mp4` y un proyecto para Premiere (`premiere.xml` + `subtitulos.srt` + LUT).

El video nunca sale de tu computador: la edición la hace tu Claude Code con herramientas gratuitas (ffmpeg y
Whisper).

## Instalar (una sola vez)

Necesitas Claude Code (app de escritorio o terminal) con tu cuenta de Claude.

1. Agrega este repositorio como marketplace e instala el plugin:

   ```
   claude plugin marketplace add sort72/intrander-factory-editor
   claude plugin install factory-editor@factory-editor
   ```

   En la app de escritorio también puedes hacerlo con **+** → **Plugins** → **Añadir**.
2. Activa la actualización automática: en Claude Code escribe `/plugin`, pestaña **Marketplaces**, elige
   `factory-editor` y activa **auto-update**.
3. Conecta Factory: en Factory ve a **Ajustes → Claude Code**, crea tu token y copia el comando que aparece.

La primera edición instala lo que falte (ffmpeg, Python y el modelo de transcripción). Tarda unos minutos.

## Usar

En Claude Code escribe `/factory:editar` o di "edita la carpeta C:\Videos\Laura con el estilo Reels". Claude te
pregunta lo que falte, te muestra un borrador y aplica los cambios que pidas ("subtítulos más grandes", "quita el
zoom del segundo 12"). Al final deja en la carpeta:

- `final.mp4`: el video terminado.
- `premiere.xml`: en Premiere, Archivo → Importar. Trae los cortes y el encuadre sobre tus archivos originales.
- `subtitulos.srt` y el LUT (`.cube`): para Premiere o CapCut.
- `receta.json`: la edición completa; si la borras, se pierde la posibilidad de pedir cambios.

## Equipos

- Windows con tarjeta NVIDIA: transcribe en la tarjeta (rápido).
- Mac con Apple Silicon (M1–M4): transcribe con MLX.
- Sin tarjeta: funciona, más lento.

## Desarrollo

```
cd plugins/factory-editor/engine
uv sync
uv run pytest -q
uv run ruff check
```
