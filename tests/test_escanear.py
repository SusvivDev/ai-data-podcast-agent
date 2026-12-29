import json, sys
from datetime import datetime, timezone
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
import escanear as e

U = timezone.utc
d = lambda *a: datetime(*a, tzinfo=U)

def test_url_canonica():
    assert e.canonica("https://X.com/a/?utm_source=rss&id=3") == "https://x.com/a?id=3"

def test_fecha_sin_hora_no_se_pierde():
    # publicado el 22 por la tarde con fecha 00:00; escaneo el 23 a las 5:00
    assert e.en_ventana(d(2026, 12, 22), d(2026, 12, 22, 4), d(2026, 12, 23, 4))
    assert not e.en_ventana(d(2026, 12, 20), d(2026, 12, 22, 4), d(2026, 12, 23, 4))

def test_lunes_cubre_desde_el_viernes():
    assert (d(2026, 12, 28, 4) - e.ventana_por_defecto(d(2026, 12, 28, 4))).days == 3
    assert (d(2026, 12, 29, 4) - e.ventana_por_defecto(d(2026, 12, 29, 4))).days == 1

def item(t, f, u): return {"titulo": t, "fuente": f, "url": u, "resumen": ""}

def test_agrupa_misma_noticia_y_separa_distintas():
    g = e.agrupar([item("HashiCorp discloses CI credential leak", "A", "u1"),
                   item("On the HashiCorp CI credential leak", "B", "u2"),
                   item("Terraform 1.17.3 released", "C", "u3")])
    assert len(g) == 2 and g[0]["tambien"][0]["fuente"] == "B"

def test_changelog_omite_versiones_sin_novedades(monkeypatch):
    md = b"## 1.2.0 (December 3, 2026)\n* **New Resource**: `x` ([#1](http://a))\n## 1.1.9 (December 2, 2026)\n* dependencies: y\n"
    monkeypatch.setattr(e, "bajar", lambda u: md)
    f = {"nombre": "P", "url": "", "enlace": "https://a.b/c", "cabecera": r"^## (.+)$", "excluir_lineas": "dependencies:"}
    r = list(e.leer_changelog(f, None, None))
    assert len(r) == 1 and r[0]["resumen"] == "New Resource: x" and r[0]["fecha"] == d(2026, 12, 3)

def test_curso_nuevo_solo_si_hay_catalogo_previo(monkeypatch):
    monkeypatch.setattr(e, "bajar", lambda u: b'"/course/cs50-ai" "/course/pottery"')
    f = {"nombre": "H", "capa": "cursos", "tipo": "catalogo", "url": "u", "base": "https://h.edu", "patron": r"(/course/[a-z0-9-]+)", "incluir": "cs50"}
    h = d(2026, 12, 28)
    assert e.leer_fuente(f, {}, h, h, {}, set())[0] == []
    assert [x["titulo"] for x in e.leer_fuente(f, {}, h, h, {}, {"https://h.edu/course/otro"})[0]] == ["Cs50 ai"]
