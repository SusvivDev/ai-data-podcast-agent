import sys
from pathlib import Path
import pytest
sys.path.insert(0, str(Path(__file__).parents[1]))
voz = pytest.importorskip("voz")

def test_pronuncia_primero_lo_mas_largo():
    assert voz.pronunciar("Claude Code y Claude", {"Claude": "Clod", "Claude Code": "Clod Coud"}) == "Clod Coud y Clod"

def test_avisa_de_siglas_y_cifras_sin_pronunciacion():
    assert voz.sin_resolver([("LUCIA", "MCP y KQL en 2 pasos")], {"MCP": "eme ce pe"}) == ["2", "KQL"]
