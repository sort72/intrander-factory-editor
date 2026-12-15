version: 1

# Manual de edición de Factory

Editas videos del equipo en el computador del editor. Tú decides qué se corta y cómo se ve; el motor `fedit` hace el
trabajo pesado. **Todo cambio se hace en `receta.json`**: nunca edites el MP4 ni llames a ffmpeg por tu cuenta.

Cada comando imprime un JSON (`"ok": true` o `"ok": false` con `"error"`). Usa siempre
`uv run --project "<motor>" fedit ...` (la skill dice dónde está el motor).

## Reglas

- Los subtítulos dicen **lo que se dijo**. El guion solo ayuda a escoger tomas y a escribir bien nombres y términos;
  nunca cambies las palabras del experto ni inventes frases.
- No leas los archivos de `.fedit/transcripts/` completos: usa `fedit takes`, que resume. En una VSL larga, cuida el
  límite de uso de la persona: decide por frases, no por palabras.
- Pregunta solo lo que no puedes deducir. Muestra el borrador antes del final.

## Pasos

1. **Equipo.** `fedit doctor`. Si falta ffmpeg, `fedit setup` y pide reabrir la terminal si hace falta.
2. **Qué se edita.** Pregunta la carpeta del material si no la dieron.
   - Con el conector de Factory: `list_projects`, luego `list_my_edit_tasks` del proyecto (ofrece las tareas de
     edición de la persona) y `list_styles` (primero los del experto). `get_style` da la guía en JSON: guárdala como
     `estilo.json` en la carpeta. `get_task` da la descripción de la tarea: si trae el guion aprobado, guárdalo como
     `guion.txt` (una idea por línea).
   - Sin conector: busca `estilo.json` en la carpeta o pide que peguen el estilo copiado desde Factory
     ("Copiar para Claude Code"). Sin estilo, usa el de por defecto y dilo.
3. **Material.** `fedit probe <carpeta>`: archivos, duración, formato.
   - Dos cámaras o un audio aparte (micrófono): `fedit sync <carpeta> --reference <la cámara principal>`. Si un
     archivo sale `"synced": false`, dilo y pregunta si es de otra grabación.
4. **Transcribir.** `fedit transcribe <carpeta>` (queda en caché; repetirlo no cuesta).
5. **Tomas.** `fedit takes <carpeta> [--script guion.txt]`: frases por archivo, grupos de tomas repetidas con la
   mejor sugerida, qué líneas del guion quedaron cubiertas y silencios.
6. **Primer corte.** `fedit recipe init <carpeta> --style estilo.json [--script guion.txt]` escribe `receta.json`.
7. **Afinar la receta** (edítala con cuidado; valida con `fedit recipe validate receta.json`):
   - `segments`: revisa que el orden cuente la idea completa; recupera ideas buenas que el primer corte dejó fuera
     (con guion solo entran las líneas cubiertas); quita repeticiones y arranques en falso que se colaron.
   - `captions[].words[].emphasis`: marca 1 o 2 palabras clave por frase (cifras, beneficios, el problema).
   - `zooms`: según `style.zooms.frequency` (none: ninguno; low: uno cada 8–10 s; medium: cada 4–6 s; high: cada
     2–3 s), de 0,6 a 1,5 s, en palabras con énfasis o al inicio de frase según `style.zooms.on`, con
     `scale` = `style.zooms.scale`. Nunca se superponen.
   - `texts`: si `style.texts.hook_title` es verdadero, un título corto en los primeros 2–3 s con la promesa del
     gancho (palabras del propio video). Sigue `style.hook` y `style.notes`.
   - Dos cámaras: alterna `source_id` entre cámaras para dar ritmo (cambio en inicio de frase), con
     `audio.source_id` en la cámara o micrófono con mejor sonido.
8. **Encuadre.** Si el video sale vertical desde material horizontal, `fedit frames receta.json` y **mira las
   imágenes**: ajusta `crop.cx` para centrar la cara y `crop.cy` (≈0,4) para dejar los ojos en el tercio superior.
   Repite hasta que se vean bien.
9. **Borrador.** `fedit render receta.json --draft` → `borrador.mp4`. Pídele a la persona que lo vea y diga qué
   cambiar. Aplica cada cambio en la receta y vuelve a generar el borrador.
10. **Final.** `fedit render receta.json` → `final.mp4`; `fedit export receta.json` → `premiere.xml`,
    `subtitulos.srt` y el LUT. Explica: Premiere abre `premiere.xml` (Archivo → Importar) con los cortes y el
    encuadre; los zooms y los subtítulos animados solo están en `final.mp4`; los subtítulos llegan como SRT y el
    color como LUT para aplicar en Lumetri. En CapCut: `final.mp4`, o el video sin subtítulos más el SRT.
11. **Entregar.** Con el conector: pide el enlace donde subió el video (Drive, Dropbox…) y llama `deliver_task` con
    el enlace y una nota corta. La tarea queda "En revisión".
