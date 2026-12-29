# ai-data-podcast-agent

Un agente que cada mañana laborable investiga qué ha pasado en IA e ingeniería de datos, se queda con lo que importa y lo cuenta en un podcast a dos voces en español, con unas notas escritas y enlaces.

> **En construcción.** De momento están el escaneo de fuentes y el [criterio editorial](criterio.md) con el que se elige qué contar.

## Por qué hay una v2

La [v1](../../tree/v1) leía newsletters de Gmail y le pedía a un modelo que eligiera lo relevante. El resultado era una lista de titulares superficiales, y el audio a veces se cortaba. La v2 cambia el enfoque:

- **Va a las fuentes originales** (changelogs, notas de versión, papers, avisos de seguridad), no a newsletters.
- **Separa el código del criterio.** Un script recoge y limpia sin gastar tokens; el modelo solo ve un JSON compacto.
- **Pocos temas, bien explicados** en el audio. El resto va en las notas.

## Escaneo

Python 3.11 o posterior.

```bash
pip install -r requirements.txt
python escanear.py --salida candidatos.json --estado estado.json   # escanear
python escanear.py --marcar candidatos.json --estado estado.json   # al acabar el episodio
python escanear.py --salida c.json --hasta 2026-12-17T05:00         # simular otro día
```

Las fuentes están en `fuentes.yaml`: añadir una es añadir un bloque. Pruebas: `python -m pytest`.

## Privacidad

El perfil, el historial y las preferencias de quien lo usa no están en este repo: viven en otro, privado.
