"""Testa a configuração feita uma única vez."""

import shutil
from pathlib import Path

import pytest

from minecraft_ia.configuracao import (
    NaoConfigurado,
    achar_instancia,
    arquivo_de_configuracao,
    carregar,
    configurar,
)
from minecraft_ia.consultas import Consultas


@pytest.fixture(autouse=True)
def launchers(pasta: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Os launchers conhecidos têm só o modpack de teste."""
    monkeypatch.setattr("minecraft_ia.mundos._pastas_padrao", lambda: [pasta])


def test_primeira_vez_orienta_a_perguntar(pasta: Path) -> None:
    """Sem configuração, a IA recebe as perguntas e os modpacks encontrados."""
    with pytest.raises(NaoConfigurado) as erro:
        Consultas().situacao()
    assert "pasta do modpack" in str(erro.value)
    estado = Consultas().ver_configuracao()
    assert estado["configurado"] is False
    assert estado["modpacks_encontrados"] == [
        {"modpack": "atm10", "pasta": str(pasta / "atm10"), "mundos": ["Teste"]}
    ]


def test_outra_sessao_aproveita_as_respostas(pasta: Path) -> None:
    """O que uma sessão guardou vale para outra, inclusive uma já aberta."""
    ja_aberta = Consultas()
    Consultas().configurar(str(pasta / "atm10"), "teste", "magia", "iniciante")
    for sessao in (ja_aberta, Consultas()):
        dados = sessao.situacao()
        assert dados["mundo"] == "Teste"
        assert dados["perfil_do_jogador"] == {"objetivo": "magia", "experiencia": "iniciante"}


def test_mudar_uma_resposta_mantem_as_outras(pasta: Path) -> None:
    """Só o que foi informado muda."""
    configurar(str(pasta / "atm10"), "Teste", "magia", "iniciante")
    nova = configurar(objetivo="tecnologia")
    assert (nova.mundo, nova.objetivo, nova.experiencia) == ("Teste", "tecnologia", "iniciante")
    assert carregar() == nova


def test_trocar_de_modpack_esquece_o_mundo(pasta: Path) -> None:
    """O mundo do modpack anterior não vale no novo, mas o perfil continua."""
    configurar(str(pasta / "atm10"), "Teste", "magia")
    shutil.copytree(pasta / "atm10", pasta / "outro")
    (pasta / "outro/saves/Teste").rename(pasta / "outro/saves/Novo")
    nova = configurar(str(pasta / "outro"))
    assert (nova.mundo, nova.objetivo) == ("", "magia")
    assert Consultas().situacao()["mundo"] == "Novo"


def test_resposta_invalida_nao_substitui_a_anterior(pasta: Path) -> None:
    """Pasta ou mundo inexistente gera erro e mantém o que estava guardado."""
    antes = configurar(str(pasta / "atm10"))
    for argumentos in (("C:/nao/existe",), ("mods",), (None, "Inexistente")):
        with pytest.raises(LookupError):
            configurar(*argumentos)
    assert carregar() == antes


@pytest.mark.parametrize("caminho", ["", "mods", "saves", "saves/Teste"])
def test_aceita_pastas_de_dentro_do_modpack(pasta: Path, caminho: str) -> None:
    """O jogador pode copiar o caminho de uma pasta próxima."""
    assert achar_instancia(f'"{pasta / "atm10" / caminho}"') == pasta / "atm10"


def test_aceita_pasta_de_fora_como_no_prism(tmp_path: Path) -> None:
    """No Prism, o jogo fica em uma subpasta da instância."""
    (tmp_path / "Meu Pack/minecraft/saves").mkdir(parents=True)
    assert achar_instancia(str(tmp_path / "Meu Pack")) == tmp_path / "Meu Pack/minecraft"


def test_configuracao_danificada_pede_de_novo(pasta: Path) -> None:
    """Um arquivo ilegível equivale a não ter configuração."""
    configurar(str(pasta / "atm10"))
    for conteudo in ("{", "[]", '{"pasta": 3}', "{}"):
        arquivo_de_configuracao().write_text(conteudo)
        assert carregar() is None


def test_mundo_temporario_nao_muda_a_configuracao(pasta: Path) -> None:
    """Olhar outro mundo vale só para a sessão que pediu."""
    shutil.copytree(pasta / "atm10/saves/Teste", pasta / "atm10/saves/Segundo")
    configurar(str(pasta / "atm10"), "Teste")
    sessao = Consultas()
    assert sessao.selecionar("segundo")["em_uso"]["mundo"] == "Segundo"
    assert Consultas().situacao()["mundo"] == "Teste"
    assert sessao.selecionar("")["em_uso"]["mundo"] == "Teste"
