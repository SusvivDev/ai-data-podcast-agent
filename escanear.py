#!/usr/bin/env python3
"""Paso 1 del embudo: lee las fuentes y deja un JSON compacto. No usa ningún modelo.

  python escanear.py --salida candidatos.json                  # escaneo normal
  python escanear.py --salida c.json --hasta 2026-12-17T05:00  # simula otro día (no guarda estado)
  python escanear.py --marcar candidatos.json --estado e.json  # al ACABAR el episodio

Con --estado se recuperan solos los días que fallaron: se mira 4 días atrás y se omite lo
ya marcado. Se marca en un paso aparte para no perder noticias si el episodio se cae a medias.
"""
import argparse, html, json, re, sys, time, unicodedata
import urllib.error, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import feedparser, yaml

MADRID = ZoneInfo("Europe/Madrid")
UTC = timezone.utc
RESUMEN = 220
DIAS_RECUPERACION = 4
MESES = "January February March April May June July August September October November December".split()


# ---------- utilidades ----------
def bajar(url, intentos=3):
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (ai-data-podcast-agent)"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except Exception:
            if i == intentos - 1:
                raise
            time.sleep(2 ** i)

def limpiar(t):
    t = html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(t or "")))
    return re.sub(r"\s+", " ", t).strip()

def recortar(t, n=RESUMEN):
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"

def canonica(url):
    """Quita parámetros de seguimiento para que la misma noticia tenga siempre la misma dirección."""
    p = urlsplit(url)
    q = [(k, v) for k, v in parse_qsl(p.query) if not k.lower().startswith("utm_") and k.lower() not in ("ref", "source", "fbclid", "gclid")]
    return urlunsplit((p.scheme, p.netloc.lower(), p.path.rstrip("/") or "/", urlencode(q), p.fragment))

def fecha_texto(t):
    """'December 3, 2026' o '2026-12-22' -> datetime UTC a medianoche."""
    if m := re.search(r"(\d{4})-(\d\d)-(\d\d)", t):
        return datetime(*map(int, m.groups()), tzinfo=UTC)
    if m := re.search(rf"({'|'.join(MESES)}) (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})", t):
        return datetime(int(m[3]), MESES.index(m[1]) + 1, int(m[2]), tzinfo=UTC)
    return None

def iso(t):
    d = datetime.fromisoformat(t.replace("Z", "+00:00"))
    return d if d.tzinfo else d.replace(tzinfo=UTC)

def elem(titulo, url, fecha, resumen="", **extra):
    return {"titulo": limpiar(titulo), "url": canonica(url), "fecha": fecha, "resumen": limpiar(resumen), **extra}


# ---------- lectores: cada uno devuelve una lista de elem() ----------
def leer_rss(f, desde, hasta):
    for intento in range(3):  # a veces un servidor contesta 200 con una página vacía
        d = feedparser.parse(bajar(f["url"]))
        if d.entries or f.get("vacio_ok"):
            break
        time.sleep(2 * intento + 1)
    else:
        raise ValueError("el feed no trae elementos")
    for e in d.entries:
        t = e.get("published_parsed") or e.get("updated_parsed")
        if t and e.get("link"):
            yield elem(e.get("title", ""), e.link, datetime(*t[:6], tzinfo=UTC), e.get("summary", ""),
                       _tags=" ".join(x.term or "" for x in e.get("tags", [])))

def leer_changelog(f, desde, hasta):
    texto = bajar(f["url"]).decode("utf-8", "replace")
    fechas = json.loads(bajar(f"https://registry.npmjs.org/{f['npm']}"))["time"] if f.get("npm") else {}
    cortes = list(re.finditer(f["cabecera"], texto, re.M))
    if not cortes:
        raise ValueError("no se reconoce ninguna versión: ¿ha cambiado el formato?")
    for i, m in enumerate(cortes):
        version = m[1].strip()
        fecha = iso(fechas[version]) if version in fechas else fecha_texto(m[0])
        if not fecha:
            continue
        cuerpo = texto[m.end(): cortes[i + 1].start() if i + 1 < len(cortes) else None]
        lineas = [l.strip() for l in cuerpo.splitlines() if l.strip()]
        if patron := f.get("excluir_lineas"):
            lineas = [l for l in lineas if not re.search(patron, l)]
        lineas = [re.sub(r"\s*\(?\[#\d+\]\([^)]*\)\)?|\]\([^)]*\)|[*\[`#]", "", l) for l in lineas]
        lineas = [l for l in lineas if l and not re.fullmatch(r"[A-Z ]+:", l)]
        if lineas:  # una versión que solo trae arreglos menores no es noticia
            ancla = re.sub(r"[^a-z0-9]+", "-", version.lower()).strip("-")
            yield elem(f"{f['nombre']} {version}", f"{f['enlace']}#{ancla}", fecha, " · ".join(lineas), _largo=600)

def leer_hashicorp_release(f, desde, hasta):
    for r in json.loads(bajar(f["url"])):
        if not r["is_prerelease"]:
            yield elem(f"{f['nombre']} {r['version']}", r["url_changelog"] + "#" + r["version"], iso(r["timestamp_created"]))

def leer_anthropic_news(f, desde, hasta):
    """La portada no tiene feed, pero lleva los artículos en JSON dentro de la página."""
    t = bajar(f["url"]).decode("utf-8", "replace").replace('\\"', '"').replace("\\\\", "\\")
    dec, vistos = json.JSONDecoder(), set()
    for m in re.finditer(r'"publishedOn":"', t):
        ini = m.start()
        for _ in range(40):  # retrocede hasta la llave que abre el artículo
            ini = t.rfind("{", 0, ini)
            if ini < 0:
                break
            try:
                o, _fin = dec.raw_decode(t, ini)
            except ValueError:
                continue
            if "publishedOn" in o:
                slug = o.get("slug", {})
                slug = slug.get("current") if isinstance(slug, dict) else slug
                if slug and o.get("title") and slug not in vistos:
                    vistos.add(slug)
                    yield elem(o["title"], f"{f['url'].rstrip('/')}/{slug}", iso(o["publishedOn"]), o.get("summary") or "")
                break
    if not vistos:
        raise ValueError("no se encuentran artículos: ¿ha cambiado la página?")

def leer_spark_news(f, desde, hasta):
    t = bajar(f["url"]).decode("utf-8", "replace")
    arts = re.findall(r'entry-title"><a href="([^"]+)">(.*?)</a>.*?entry-date">(.*?)</div>.*?entry-content">(.*?)</article>', t, re.S)
    if not arts:
        raise ValueError("no se encuentran noticias: ¿ha cambiado la página?")
    for url, tit, fecha, cuerpo in arts:
        if d := fecha_texto(fecha):
            yield elem(tit, "https://spark.apache.org" + url, d, cuerpo)

def leer_kev(f, desde, hasta):
    for v in json.loads(bajar(f["url"]))["vulnerabilities"]:
        yield elem(f"{v['cveID']}: {v['vulnerabilityName']}", f"https://nvd.nist.gov/vuln/detail/{v['cveID']}",
                   fecha_texto(v["dateAdded"]), v["shortDescription"], alerta=True)

def leer_hn(f, desde, hasta):
    q = urlencode({"tags": "story", "hitsPerPage": 200,
                   "numericFilters": f"created_at_i>{int(desde.timestamp())},created_at_i<{int(hasta.timestamp())},points>={f['min_votos']}"})
    for h in json.loads(bajar(f"{f['url']}?{q}"))["hits"]:
        hilo = f"https://news.ycombinator.com/item?id={h['objectID']}"
        yield elem(h["title"], h.get("url") or hilo, iso(h["created_at"]), votos=h["points"], comentarios=h.get("num_comments") or 0, hilo=hilo)

def leer_hf_papers(f, desde, hasta):
    """Ranking de la SEMANA, no del día: un paper recién salido aún no tiene votos, y mirando solo
    su primer día los importantes se escapan. El estado evita repetir los ya vistos."""
    semanas = {(hasta - timedelta(days=d)).strftime("%G-W%V") for d in (0, 3)}
    leidas = 0
    for s in sorted(semanas):
        try:
            datos = json.loads(bajar(f"{f['url']}?week={s}", intentos=2))
            leidas += 1
        except urllib.error.HTTPError as err:  # el lunes la semana nueva aún no existe
            if err.code not in (400, 404) or (s == max(semanas) and not leidas):
                raise
            datos = []
        for x in datos:
            p = x["paper"]
            if p.get("upvotes", 0) >= f["min_votos"]:
                yield elem(p["title"], f"https://arxiv.org/abs/{p['id']}", iso(p["submittedOnDailyAt"]),
                           p.get("ai_summary") or p.get("summary", ""), votos=p["upvotes"],
                           _tags=" ".join(p.get("ai_keywords") or []), _reciente=True)

def leer_catalogo(f, desde, hasta):
    """Índices sin feed (cursos, propuestas de MCP): saca los enlaces; main() los compara con los ya conocidos."""
    vistos = {}
    for n in range(f.get("paginas", 1)):
        t = bajar(f["url"] + (f"?page={n}" if n else "")).decode("utf-8", "replace")
        for ruta in re.findall(f["patron"], t):
            if f.get("incluir") is None or re.search(f["incluir"], ruta.rsplit("/", 1)[-1].replace("-", " "), re.I):
                vistos[ruta] = 1
    if not vistos:
        raise ValueError("no se encuentran enlaces: ¿ha cambiado la página?")
    for ruta in vistos:
        partes = ruta.strip("/").split("/")
        nombre = " ".join(partes if f.get("titulo_ruta") else partes[-1:])
        yield elem(re.sub(r"[-\s]+", " ", nombre).capitalize(), f["base"] + ruta, hasta)

LECTORES = {k[5:]: v for k, v in globals().items() if k.startswith("leer_")}


# ---------- filtro mecánico ----------
def en_ventana(fecha, desde, hasta):
    """Muchas fuentes dan solo el día (medianoche). Cuentan si ESE DÍA toca la ventana: si no,
    lo publicado por la tarde con fecha 00:00 se perdería siempre."""
    if fecha.time() == datetime.min.time():
        return fecha + timedelta(days=1) > desde and fecha <= hasta
    return desde <= fecha <= hasta

def leer_fuente(f, cfg, desde, hasta, vistos, conocidos):
    try:
        todos = list(LECTORES[f["tipo"]](f, desde, hasta))
    except Exception as e:
        return [], {"ok": False, "error": f"{type(e).__name__}: {e}"[:200]}
    if f["tipo"] == "catalogo":
        urls = {e["url"] for e in todos}
        nuevos = [e for e in todos if e["url"] not in conocidos] if conocidos else []
        salud = {"ok": True, "enlaces": len(urls), "nuevos": len(nuevos)} | ({} if conocidos else {"primera_vez": True})
        return [{"fuente": f["nombre"], "capa": f["capa"], **e, "resumen": f.get("aviso", "Curso nuevo en el catálogo")} for e in nuevos], salud | {"_urls": sorted(urls)}
    fechas = [e["fecha"] for e in todos if e["fecha"] <= hasta]
    salud = {"ok": True, "ultima": max(fechas).date().isoformat() if fechas else None}
    out, titulos = [], set()
    for e in todos:
        reciente = e.pop("_reciente", False) and e["fecha"] <= hasta
        if not (reciente or en_ventana(e["fecha"], desde, hasta)) or e["url"] in vistos or e["titulo"] in titulos:
            continue
        etiquetas = e.pop("_tags", "")
        texto = f"{e['titulo']} {etiquetas} {e['resumen']}"
        if f.get("incluir") and not re.search(f["incluir"], texto, re.I): continue
        if f.get("excluir") and re.search(f["excluir"], texto, re.I): continue
        if f.get("solo_stack") and not re.search(cfg["stack"], texto, re.I): continue
        titulos.add(e["titulo"])
        # En los feeds solo cuenta el titular: en el cuerpo, "incident" o "no longer" salen por cualquier cosa.
        donde = f"{e['titulo']} {etiquetas}" if f["tipo"] == "rss" else texto
        if f.get("siempre_alerta") or (f["capa"] in ("stack", "seguridad") and re.search(cfg["alerta"], donde, re.I)):
            e["alerta"] = True
        e["resumen"] = recortar(e["resumen"], e.pop("_largo", RESUMEN))
        out.append({"fuente": f["nombre"], "capa": f["capa"], **e})
    clave = (lambda e: e["votos"]) if f["tipo"] in ("hn", "hf_papers") else (lambda e: (e.get("alerta", False), e["fecha"]))
    out.sort(key=clave, reverse=True)
    tope = f.get("max", 12)
    salud |= {"nuevos": len(out)} | ({"recortados": len(out) - tope, "_fuera": [e["url"] for e in out[tope:]]} if len(out) > tope else {})
    return out[:tope], salud


# ---------- agrupación ----------
VACIAS = set("""the a an of for in on to and or with from by is are how why what your you our we its it this that new now
introducing available generally general public preview launched release released using use based via at as into be can more
azure databricks claude openai anthropic google model models agent agents data code ai llm llms learning""".split())

def palabras(t):
    t = unicodedata.normalize("NFKD", t.lower())
    return {p for p in re.findall(r"[a-z0-9][a-z0-9.\-]*[a-z0-9]", t) if p not in VACIAS and len(p) > 2}

def agrupar(items):
    """Junta la misma noticia contada por varias fuentes. Prudente a propósito: es peor fundir
    dos noticias distintas que dejar una repetida, que el modelo ya sabe reconocer."""
    grupos = []
    for it in items:
        p = palabras(it["titulo"])
        for g in grupos:
            comunes = p & g["_p"]
            if it["url"] == g["items"][0]["url"] or (
                it["fuente"] not in {x["fuente"] for x in g["items"]}
                and len(comunes) >= 3 and len(comunes) / min(len(p), len(g["_p"])) >= 0.6):
                g["items"].append(it)
                break
        else:
            grupos.append({"_p": p, "items": [it]})
    out = []
    for g in grupos:
        principal, *resto = g["items"]
        if resto:
            principal["tambien"] = [{"fuente": r["fuente"], "url": r.get("hilo") or r["url"]} for r in resto]
            principal["_urls"] = [r["url"] for r in resto]
            for r in resto:
                for k in ("votos", "comentarios", "hilo", "alerta"):
                    if k in r: principal.setdefault(k, r[k])
        out.append(principal)
    return out


def ventana_por_defecto(hasta):
    """De martes a viernes, un día. El lunes, desde el viernes a la misma hora."""
    return hasta - timedelta(days=3 if hasta.astimezone(MADRID).weekday() == 0 else 1)

def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--fuentes", default=Path(__file__).with_name("fuentes.yaml"), type=Path)
    a.add_argument("--salida", type=Path)
    a.add_argument("--estado", type=Path, help="JSON con lo ya escaneado (vive en el repo de memoria)")
    a.add_argument("--marcar", type=Path, metavar="CANDIDATOS")
    a.add_argument("--hasta", help="fecha y hora de Madrid, para simular otro día")
    a.add_argument("--desde", help="fecha y hora de Madrid")
    o = a.parse_args()

    estado = json.loads(o.estado.read_text()) if o.estado and o.estado.exists() else {}
    vistos, catalogos = estado.get("vistos", {}), estado.get("catalogos", {})
    if o.marcar:
        if not o.estado: a.error("--marcar necesita --estado")
        hoy = datetime.now(UTC).date()
        # Lo que no cupo en el tope también se marca: si no, volvería mañana como si fuera nuevo.
        for u in json.loads(o.marcar.with_name(o.marcar.stem + ".marcas.json").read_text())["fuera"]:
            vistos[u] = hoy.isoformat()
        for c in json.loads(o.marcar.read_text())["candidatos"]:
            for u in [c["url"], *c.get("urls_agrupadas", [])]:
                vistos[u] = hoy.isoformat()
        limite = (hoy - timedelta(days=60)).isoformat()
        vistos = {u: d for u, d in vistos.items() if d >= limite}
        for k, urls in json.loads(o.marcar.with_name(o.marcar.stem + ".marcas.json").read_text())["catalogos"].items():
            catalogos[k] = sorted({*catalogos.get(k, []), *urls})  # sumar, no sustituir: una página a medias no borra
        o.estado.write_text(json.dumps({"vistos": vistos, "catalogos": catalogos}, indent=0, sort_keys=True))
        return print(f"{len(vistos)} noticias y {sum(map(len, catalogos.values()))} enlaces de catálogo en el estado")
    if not o.salida: a.error("falta --salida")

    local = lambda t: datetime.fromisoformat(t).replace(tzinfo=MADRID).astimezone(UTC)
    hasta = local(o.hasta) if o.hasta else datetime.now(UTC)
    desde = local(o.desde) if o.desde else ventana_por_defecto(hasta)
    if vistos and not o.desde and not o.hasta:
        desde = min(desde, hasta - timedelta(days=DIAS_RECUPERACION))

    cfg = yaml.safe_load(o.fuentes.read_text(encoding="utf-8"))
    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda f: leer_fuente(f, cfg, desde, hasta, vistos, set(catalogos.get(f['id'], []))), cfg["fuentes"]))
    items = agrupar([i for r, _ in res for i in r])
    items.sort(key=lambda e: not e.get("alerta", False))
    for n, e in enumerate(items, 1):
        e["fecha"] = e["fecha"].date().isoformat()
        if u := e.pop("_urls", None): e["urls_agrupadas"] = u
        if not e["resumen"]: del e["resumen"]
        items[n - 1] = {"n": n, **e}
    salud = {f["id"]: s for f, (_, s) in zip(cfg["fuentes"], res)}
    doc = {"desde": desde.astimezone(MADRID).isoformat(timespec="minutes"), "hasta": hasta.astimezone(MADRID).isoformat(timespec="minutes"),
           "candidatos": items}
    cats = {k: s.pop("_urls") for k, s in salud.items() if "_urls" in s}
    fuera = [u for s in salud.values() for u in s.pop("_fuera", [])]
    o.salida.with_name(o.salida.stem + ".marcas.json").write_text(json.dumps({"catalogos": cats, "fuera": fuera}), encoding="utf-8")
    # Una línea por candidato: compacto para el modelo y legible para una persona.
    cab = json.dumps({k: v for k, v in doc.items() if k != "candidatos"}, ensure_ascii=False)[:-1]
    o.salida.write_text(cab + ', "candidatos": [\n' + ",\n".join(json.dumps(i, ensure_ascii=False) for i in items) + "\n]}\n", encoding="utf-8")
    o.salida.with_name(o.salida.stem + ".salud.json").write_text(json.dumps(salud, ensure_ascii=False, indent=1), encoding="utf-8")

    caidas = [k for k, s in salud.items() if not s["ok"]]
    print(f"{len(items)} candidatos ({sum(bool(i.get('alerta')) for i in items)} posibles alertas), "
          f"{o.salida.stat().st_size / 1024:.0f} KB; {len(salud) - len(caidas)}/{len(salud)} fuentes bien")
    for k in caidas: print(f"  FALLA {k}: {salud[k]['error']}")
    return 1 if len(caidas) > len(salud) / 2 else 0

if __name__ == "__main__":
    sys.exit(main())
