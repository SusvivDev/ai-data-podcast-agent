import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parents[1]))
import joyas as g

def j(clave, area="mcp", url=None, alias=("x",), **k):
    return {"clave": clave, "tema": "Tema " + clave, "alias": [a + clave if a == "x" else a for a in alias], "area": area,
            "url": url or f"https://a.b/{clave}", "por_que_no_obvia": "p", "origen": "agente", "estado": "pendiente", **k}

def test_rechaza_mismo_enlace_otro_nombre_e_incompletas():
    lista = [j("eventos", alias=("Suscripciones en MCP",), estado="contada", fecha="2026-12-01")]
    fuera = g.anadir(lista, [j("otra", url="https://A.b/eventos/?utm_source=z"), j("subs", alias=("suscripciones en mcp",)),
                             {"clave": "coja"}, j("nueva")])
    assert [c for c, _ in fuera] == ["otra", "subs", "coja"]
    assert [x["clave"] for x in lista] == ["eventos", "nueva"]

def test_no_repite_area_del_dia_anterior_y_prioriza_al_oyente():
    lista = [j("a", estado="contada", fecha="2026-12-28"), j("b"), j("c", "terraform"), j("d", "azure", origen="oyente")]
    assert [x["clave"] for x in g.siguientes(lista)] == ["d", "c", "b"]

def test_si_solo_queda_un_area_la_usa():
    assert [x["clave"] for x in g.siguientes([j("a", estado="contada", fecha="2026-12-28"), j("b"), j("c")])] == ["b", "c"]
