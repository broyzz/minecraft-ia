"""Testa a conexão com o aplicativo do Claude."""

import json
from pathlib import Path

import pytest

from minecraft_ia.instalador import NOME, comando, desinstalar, instalar


def test_instalar_preserva_o_resto(tmp_path: Path) -> None:
    """Instalar duas vezes não duplica nem apaga outras configurações."""
    arquivo = tmp_path / "claude_desktop_config.json"
    original = {"preferences": {"tema": "é"}, "mcpServers": {"outro": {"command": "x"}}}
    arquivo.write_text(json.dumps(original), "utf-8")
    instalar([arquivo])
    instalar([arquivo])
    dados = json.loads(arquivo.read_text("utf-8"))
    assert dados["mcpServers"] == {"outro": {"command": "x"}, NOME: comando()}
    assert dados["preferences"] == original["preferences"]
    copias = list(tmp_path.glob("*.bak"))
    assert len(copias) == 1
    assert json.loads(copias[0].read_text("utf-8")) == original
    desinstalar([arquivo])
    assert json.loads(arquivo.read_text("utf-8")) == original


def test_configuracao_invalida_nao_e_alterada(tmp_path: Path) -> None:
    """Um arquivo em formato inesperado fica como estava."""
    arquivo = tmp_path / "claude_desktop_config.json"
    arquivo.write_text("[]")
    with pytest.raises(ValueError, match="nada foi alterado"):
        instalar([arquivo])
    assert arquivo.read_text() == "[]"
