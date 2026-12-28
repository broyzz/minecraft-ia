"""Testa as respostas entregues à IA sobre um mundo no formato do ATM10."""

import os
from pathlib import Path

import pytest

from minecraft_ia.configuracao import configurar
from minecraft_ia.consultas import Consultas

from .conftest import MISSAO_LIVRE, MISSAO_PRESA, UUID, Longo, bloco, gravar_regiao, pilha


@pytest.fixture
def consultas(pasta: Path, monkeypatch: pytest.MonkeyPatch) -> Consultas:
    """Consultas que enxergam só o mundo de teste."""
    monkeypatch.setattr("minecraft_ia.mundos._pastas_padrao", lambda: [pasta])
    configurar(str(pasta / "atm10"))
    return Consultas()


def test_situacao(consultas: Consultas) -> None:
    """A situação reúne tempo, posição, itens carregados e progresso."""
    dados = consultas.situacao()
    assert dados["mundo"] == "Teste"
    assert dados["dia_do_mundo"] == 7
    assert dados["horas_jogadas"] == 1.5
    assert dados["mortes"] == 2
    assert dados["posicao"] == (10, 70, -6)
    assert dados["itens_carregados"]["equipado"] == {"minecraft:iron_helmet": 1}
    assert dados["itens_carregados"]["baú do End"] == {"minecraft:diamond": 3}
    assert (dados["missoes_concluidas"], dados["missoes_no_modpack"]) == (1, 3)
    assert dados["conquistas_recentes"] == ["minecraft:story/root"]


def test_itens_somam_inventario_mochila_e_bau(consultas: Consultas) -> None:
    """A soma inclui todos os lugares e mostra onde cada item está."""
    dados = consultas.itens("iron ingot")
    assert dados["itens"][0]["quantidade"] == 4 + 6 + 90
    assert len(dados["itens"][0]["onde"]) == 3


def test_itens_que_nao_sao_do_jogador_ficam_de_fora(consultas: Consultas) -> None:
    """Trocas, melhorias e estruturas não contam; lugares incertos vêm separados."""
    dados = consultas.itens()
    assert not {i["item"] for i in dados["itens"]} & {
        "a:troca",
        "a:vaso",
        "a:melhoria",
        "a:estrutura",
        "a:incerto",
    }
    assert [r["itens"] for r in dados["talvez_do_jogador"]] == [{"a:incerto": 1}]


def test_mapa_e_relido_quando_muda(consultas: Consultas, pasta: Path) -> None:
    """Uma região alterada depois da primeira consulta é lida de novo."""
    consultas.baus()
    regiao = pasta / "atm10/saves/Teste/region/r.0.0.mca"
    antes = regiao.stat().st_mtime
    gravar_regiao(
        regiao,
        [
            {
                "InhabitedTime": Longo(99_999),
                "block_entities": [bloco("minecraft:chest", 1, 1, Items=[pilha("a:novo", 2)])],
            }
        ],
    )
    os.utime(regiao, (antes + 5, antes + 5))
    assert [r["itens"] for r in consultas.baus()["recipientes"]] == [{"a:novo": 2}]


def test_mapa_danificado_e_informado(consultas: Consultas, pasta: Path) -> None:
    """Um chunk ilegível não derruba a consulta, mas aparece no resultado."""
    regiao = pasta / "atm10/saves/Teste/region/r.0.0.mca"
    dados = bytearray(regiao.read_bytes())
    dados[8192 + 5 : 8192 + 30] = b"\xff" * 25
    regiao.write_bytes(dados)
    assert consultas.itens()["partes_do_mapa_nao_lidas"] == 1


def test_missoes_disponiveis(consultas: Consultas) -> None:
    """Só aparece a missão liberada, comparada com os itens do jogador."""
    dados = consultas.missoes_disponiveis()
    assert [m["id"] for m in dados["missoes"]] == [MISSAO_LIVRE]
    missao = dados["missoes"][0]
    assert missao["titulo"] == "Iron Age"
    assert missao["capitulo"] == "Getting Started"
    assert missao["prontidao"] == 1.0
    assert missao["falta"][0]["precisa"] == 100
    assert missao["falta"][0]["tem"] == 100


def test_detalhe_da_missao(consultas: Consultas) -> None:
    """O detalhe traz texto limpo, ligações e filtros de itens."""
    missao = consultas.detalhe_missao("iron age")["missoes"][0]
    assert missao["descricao"] == "Smelt Iron & more.\n\nGood luck!"
    assert missao["depende_de"][0]["feita"] is True
    assert missao["libera"][0]["id"] == MISSAO_PRESA
    presa = consultas.detalhe_missao(MISSAO_PRESA)["missoes"][0]
    assert presa["disponivel"] is False
    assert presa["tarefas"][0]["aceita"] == ["a:um", "a:dois"]
    assert presa["tarefas"][0]["aceita_tags"] == ["c:gems"]


def test_capitulos(consultas: Consultas) -> None:
    """O capítulo mostra feitas, disponíveis e total."""
    assert consultas.capitulos()["capitulos"] == [
        {"capitulo": "Getting Started", "feitas": 1, "disponiveis": 1, "total": 3}
    ]


def test_progresso_do_time(consultas: Consultas, pasta: Path) -> None:
    """Quando o jogador está em um time, vale o progresso do time."""
    save = pasta / "atm10/saves/Teste"
    (save / "ftbteams/party").mkdir(parents=True)
    (save / "ftbteams/party/time.snbt").write_text(f'{{ ranks: {{ {UUID}: "owner" }} }}')
    (save / "ftbquests/time.snbt").write_text("{ completed: { } }")
    assert consultas.situacao()["missoes_concluidas"] == 0


def test_selecionar_mundo(consultas: Consultas) -> None:
    """A seleção aceita parte do nome e recusa mundos inexistentes."""
    assert consultas.selecionar("test")["em_uso"]["mundo"] == "Teste"
    with pytest.raises(LookupError):
        consultas.selecionar("nada parecido")
    assert consultas.mundos()["em_uso"]["mundo"] == "Teste"


def test_nada_no_save_e_alterado(consultas: Consultas, pasta: Path) -> None:
    """As consultas são somente leitura."""

    def retrato() -> dict[Path, tuple[int, bytes]]:
        return {a: (a.stat().st_mtime_ns, a.read_bytes()) for a in pasta.rglob("*") if a.is_file()}

    antes = retrato()
    consultas.situacao()
    consultas.itens()
    consultas.missoes_disponiveis()
    assert retrato() == antes
