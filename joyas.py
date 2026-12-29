#!/usr/bin/env python3
"""Lleva la lista de joyas (joyas.yaml, en el repo de memoria) para que no se repitan.

  python joyas.py joyas.yaml siguiente                      # las 3 mejores para hoy y si toca reponer
  python joyas.py joyas.yaml anadir nuevas.json             # rechaza las repetidas y las incompletas
  python joyas.py joyas.yaml contada mcp-eventos            # al ACABAR el episodio
  python joyas.py joyas.yaml sabida mcp-eventos             # el oyente ya la conocía
  python joyas.py joyas.yaml claves                         # todo lo que ya está, para comparar
"""
import json, re, sys, unicodedata
from collections import Counter
from datetime import date
from pathlib import Path

import yaml

from escanear import canonica

MINIMO = 10     # por debajo, toca reponer
OBJETIVO = 20
OBLIGATORIOS = ("clave", "tema", "alias", "area", "url", "por_que_no_obvia")
CABECERA = """# Cosas que ya existen y merece la pena conocer. La gestiona joyas.py: no borrar nunca las contadas.
# estado: pendiente | contada | sabida     origen: oyente | agente
# caso_real: enlace a alguien que lo usa de verdad | sin buscar | no encontrado
"""

def norm(t):
    t = unicodedata.normalize("NFKD", str(t).lower()).encode("ascii", "ignore").decode()
    return " ".join(re.findall(r"[a-z0-9]+", t))

def nombres(j):
    return {norm(x) for x in [j["clave"], j["tema"], *j["alias"]]}

def repetida(nueva, lista):
    for j in lista:
        if canonica(j["url"]) == canonica(nueva["url"]):
            return f"mismo enlace que «{j['clave']}»"
        if comun := nombres(j) & nombres(nueva):
            return f"mismo nombre que «{j['clave']}»: {sorted(comun)[0]}"

def anadir(lista, nuevas):
    """Devuelve los rechazos. Añade el resto a la lista."""
    fuera = []
    for n in nuevas:
        if faltan := [c for c in OBLIGATORIOS if not n.get(c)]:
            fuera.append((n.get("clave", "?"), "faltan " + ", ".join(faltan)))
        elif motivo := repetida(n, lista):
            fuera.append((n["clave"], motivo))
        else:
            lista.append({**{c: n[c] for c in OBLIGATORIOS}, "caso_real": n.get("caso_real", "sin buscar"),
                          "origen": n.get("origen", "agente"), "estado": "pendiente"})
    return fuera

def siguientes(lista, n=3):
    """Primero las que pidió el oyente; nunca la misma área que la última contada, si hay otra."""
    pend = [j for j in lista if j["estado"] == "pendiente"]
    contadas = sorted((j for j in lista if j["estado"] == "contada"), key=lambda j: str(j["fecha"]))
    ultima = contadas[-1]["area"] if contadas else None
    veces = Counter(j["area"] for j in contadas)
    orden = sorted(pend, key=lambda j: (j["area"] == ultima, j["origen"] != "oyente", veces[j["area"]]))
    out, areas = [], set()
    for j in orden + orden:  # primera vuelta, un área distinta cada una; segunda, lo que quede
        if len(out) < n and j not in out and (j["area"] not in areas or len(areas) == len({x["area"] for x in pend})):
            out.append(j); areas.add(j["area"])
    return out

def main(ruta, orden, *resto):
    ruta = Path(ruta)
    lista = yaml.safe_load(ruta.read_text(encoding="utf-8")) or []
    if orden == "siguiente":
        for j in siguientes(lista):
            print(json.dumps(j, ensure_ascii=False, default=str))
        cuenta = Counter({a: 0 for a in {j["area"] for j in lista}})
        cuenta.update(j["area"] for j in lista if j["estado"] == "pendiente")
        if (total := sum(cuenta.values())) < MINIMO:
            print(f"REPONER: quedan {total}; subir hasta {OBJETIVO}, empezando por «{min(cuenta, key=cuenta.get)}»")
        return 0
    if orden == "claves":
        for j in lista:
            print(f"{j['clave']} [{j['estado']}]: {'; '.join([j['tema'], *j['alias']])}")
        return 0
    if orden == "anadir":
        antes = len(lista)
        for clave, motivo in anadir(lista, json.loads(Path(resto[0]).read_text(encoding="utf-8"))):
            print(f"  RECHAZADA {clave}: {motivo}")
        print(f"{len(lista) - antes} añadidas")
    elif orden in ("contada", "sabida"):
        j = next((j for j in lista if j["clave"] == resto[0]), None)
        if not j:
            sys.exit(f"no existe la joya «{resto[0]}»")
        j |= {"estado": orden, "fecha": date.today().isoformat()}
        print(f"{j['clave']}: {orden}")
    else:
        sys.exit(__doc__)
    ruta.write_text(CABECERA + yaml.safe_dump(lista, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    return 0

if __name__ == "__main__":
    if len(sys.argv) < 3:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
