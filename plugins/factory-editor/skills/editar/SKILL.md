---
name: editar
description: Edita videos del equipo en este computador siguiendo un estilo de edición de Factory (cortes de silencios y tomas repetidas, subtítulos con estilo, color con LUT, zooms, reencuadre a 9:16 y exportación a Premiere). Úsala cuando la persona pida editar una carpeta de videos, aplicar un estilo de edición, sacar un primer corte, o escriba /factory:editar.
---

# Editar videos con el estilo de Factory

El motor de edición está en la carpeta `engine` de este plugin: dos niveles arriba de la carpeta de esta skill
(`<carpeta de esta skill>/../../engine`). Se usa siempre así, desde cualquier carpeta:

```
uv run --project "<carpeta de esta skill>/../../engine" fedit <comando> ...
```

Si `uv` no existe: en Windows `winget install --id astral-sh.uv -e`, en Mac `brew install uv` (o
`curl -LsSf https://astral.sh/uv/install.sh | sh`). La primera vez uv descarga Python y las librerías: tarda unos
minutos, avísale a la persona.

## Qué instrucciones seguir

1. Si tienes las herramientas del conector de Factory (`get_playbook`, `list_styles`, `get_style`…), llama
   `get_playbook` y sigue ese manual: es la versión vigente.
2. Si no, sigue `playbook.md`, en esta misma carpeta.

Habla con la persona en español, sin jerga técnica, y muéstrale el borrador antes del video final.
