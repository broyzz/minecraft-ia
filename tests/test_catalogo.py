"""Testa receitas, tags e guias."""

import json
import os
import time
from pathlib import Path
from typing import Any

import pytest

from minecraft_ia.catalogo import Catalogo, CatalogoEmPreparo
from minecraft_ia.configuracao import configurar
from minecraft_ia.consultas import Consultas
from minecraft_ia.missoes import _tarefa
from minecraft_ia.receitas import Parte, condicoes_atendidas, interpretar_receita


@pytest.fixture
def consultas(pasta: Path, monkeypatch: pytest.MonkeyPatch) -> Consultas:
    """Consultas que enxergam só o mundo de teste."""
    monkeypatch.setattr("minecraft_ia.mundos._pastas_padrao", lambda: [pasta])
    configurar(str(pasta / "atm10"))
    return Consultas()


def exportar(
    instancia: Path,
    receitas: dict[str, dict[str, Any]],
    idade: float = 60,
    tags: dict[str, list[str]] | None = None,
) -> None:
    """Imita os arquivos gravados pelo comando /kubejs export debug."""
    pasta = instancia / "local/kubejs/export"
    pasta.mkdir(parents=True, exist_ok=True)
    nomes = []
    for ident, dados in receitas.items():
        nome = f"recipes/{ident.replace(':', '/', 1)}.json"
        nomes.append(nome)
        (pasta / nome).parent.mkdir(parents=True, exist_ok=True)
        (pasta / nome).write_text(json.dumps(dados), "utf-8")
    for tag, valores in (tags or {}).items():
        nome = f"tags/minecraft:item/{tag}.json"
        nomes.append(nome)
        arquivo = pasta / nome.replace(":", "/")
        arquivo.parent.mkdir(parents=True, exist_ok=True)
        arquivo.write_text(json.dumps(valores), "utf-8")
    (pasta / "index.json").write_text(json.dumps([*nomes, "mods.json"]), "utf-8")
    momento = time.time() - idade
    os.utime(pasta / "index.json", (momento, momento))


def test_como_fazer_compara_com_o_estoque(consultas: Consultas) -> None:
    """A receita soma o desenho, abre as tags e mostra o que falta."""
    dados = consultas.como_fazer("iron press")
    assert dados["item"] == "maquinas:prensa"
    assert dados["nome"] == "Iron Press"
    assert dados["receitas_confirmadas"] is False
    assert "/kubejs export debug" in dados["aviso"]
    barras, diamante = dados["receitas"][0]["ingredientes"]
    assert (barras["precisa"], barras["tem"], barras["falta"]) == (
        2,
        {"minecraft:iron_ingot": 100},
        0,
    )
    assert (diamante["tem"], diamante["falta"]) == ({"minecraft:diamond": 3}, 0)
    assert dados["receitas"][0]["produz"] == [{"item": "maquinas:prensa", "quantidade": 2}]


def test_receita_de_mod_ausente_fica_de_fora(consultas: Consultas) -> None:
    """Receitas cuja condição não é atendida não existem no jogo."""
    with pytest.raises(LookupError, match="Nenhum item"):
        consultas.como_fazer("maquinas:extra")


def test_para_que_serve_considera_tags(consultas: Consultas) -> None:
    """Um item usado por meio de uma tag também aparece."""
    dados = consultas.para_que_serve("minecraft:iron_ingot")
    assert [uso["produz"] for uso in dados["usos"]] == ["maquinas:prensa"]
    assert consultas.para_que_serve("minecraft:iron_ingot", mod="outro")["usos"] == []


def test_exportacao_substitui_as_receitas_dos_mods(consultas: Consultas, pasta: Path) -> None:
    """Com a exportação, valem as receitas finais do modpack."""
    consultas.como_fazer("maquinas:prensa")
    for arquivo in (pasta / "atm10/mods").glob("*.jar"):
        os.utime(arquivo, (1, 1))
    final = {
        "type": "minecraft:crafting_shapeless",
        "ingredients": [{"item": "minecraft:dirt"}, {"item": "minecraft:dirt"}],
        "result": {"id": "maquinas:prensa", "count": 1},
    }
    exportar(pasta / "atm10", {"kubejs:maquinas/prensa": final}, idade=20)
    dados = consultas.como_fazer("maquinas:prensa")
    assert [r["id"] for r in dados["receitas"]] == ["kubejs:maquinas/prensa"]
    assert dados["receitas"][0]["ingredientes"][0]["falta"] == 2


def test_exportacao_substitui_as_tags_dos_mods(pasta: Path, tmp_path: Path) -> None:
    """Valem as tags finais, com referências opcionais abertas e itens removidos fora."""
    instancia = pasta / "atm10"
    tags = {"c:ingots/iron": ["#c:extra?", "a:barra?"], "c:extra": ["a:outra", "#c:ausente?"]}
    exportar(instancia, {}, tags=tags)
    catalogo = Catalogo(instancia, tmp_path / "base")
    catalogo.montar()
    assert sorted(catalogo.itens_da_tag("c:ingots/iron")) == ["a:barra", "a:outra"]
    assert catalogo.totais()["arquivos_nao_lidos"] == 0


def test_situacao_da_exportacao(pasta: Path, tmp_path: Path) -> None:
    """A exportação só é confiável enquanto o modpack não muda."""
    instancia = pasta / "atm10"
    exportar(instancia, {}, idade=-60)
    indice = instancia / "local/kubejs/export/index.json"
    catalogo = Catalogo(instancia, tmp_path / "base")
    assert catalogo._exportacao() is None, "exportação recente demais pode estar incompleta"
    os.utime(indice, (time.time() - 20, time.time() - 20))
    catalogo.montar()
    assert "mudou depois" in catalogo.situacao()["aviso"]
    os.utime(indice, (time.time() + 60, time.time() + 60))
    assert catalogo.situacao() == {"receitas_confirmadas": True}


def test_guias(consultas: Consultas) -> None:
    """A busca acha livros, páginas em Markdown e cenas do Ponder."""
    livro = consultas.buscar_guias("plates")["paginas"]
    assert [p["titulo"] for p in livro] == ["First Steps"]
    assert "The Press makes plates." in consultas.ler_guia(livro[0]["id"])["texto"]
    rede = consultas.buscar_guias("cables", mod="maquinas")["paginas"][0]
    assert consultas.ler_guia(rede["id"])["texto"] == "# Networks\n\nUse cables."
    cena = consultas.buscar_guias("rotation")["paginas"][0]
    assert cena["titulo"] == "Using the Press"
    with pytest.raises(LookupError):
        consultas.ler_guia("nada")


def test_base_so_e_refeita_quando_o_modpack_muda(pasta: Path, tmp_path: Path) -> None:
    """A segunda preparação aproveita a base pronta."""
    catalogo = Catalogo(pasta / "atm10", tmp_path / "base")
    with pytest.raises(CatalogoEmPreparo):
        catalogo.preparar()
    antiga = tmp_path / "base" / f"{catalogo._codigo}-v0.sqlite"
    de_outro_modpack = tmp_path / "base/outro-v0.sqlite"
    for arquivo in (antiga, de_outro_modpack):
        arquivo.parent.mkdir(exist_ok=True)
        arquivo.touch()
    catalogo.montar()
    assert (antiga.exists(), de_outro_modpack.exists()) == (False, True)
    catalogo.preparar(30)
    catalogo.preparar()
    (pasta / "atm10/mods/novo.jar").write_bytes(b"quebrado")
    catalogo.preparar(30)
    assert catalogo.totais()["arquivos_nao_lidos"] == 1


@pytest.mark.parametrize(
    ("dados", "entradas", "saidas"),
    [
        (
            {"type": "a:b", "ingredient": [{"item": "a:x"}, {"tag": "a:y"}], "result": "a:z"},
            [Parte(("a:x", "#a:y"))],
            [Parte(("a:z",))],
        ),
        (
            {
                "type": "a:b",
                "item_inputs": [{"amount": 3, "item": "a:x"}],
                "fluid_inputs": {"fluid": "a:agua", "amount": 500},
                "item_outputs": [{"item": "a:z", "amount": 2, "probability": 0.5}],
            },
            [Parte(("a:x",), 3), Parte(("fluido:a:agua",), 500)],
            [Parte(("a:z",), 2)],
        ),
        (
            {
                "type": "a:b",
                "materials": [{"count": 8, "ingredient": {"item": "a:x"}}],
                "outputs": [{"item": {"item": "a:z", "count": 4}}],
            },
            [Parte(("a:x",), 8)],
            [Parte(("a:z",), 4)],
        ),
        (
            {
                "type": "a:b",
                "input": {"item": "a:x"},
                "drops": {"type": "a:itens", "items": [{"result": {"id": "a:z", "count": 2}}]},
            },
            [Parte(("a:x",))],
            [Parte(("a:z",), 2)],
        ),
    ],
)
def test_formatos_de_receita(
    dados: dict[str, Any], entradas: list[Parte], saidas: list[Parte]
) -> None:
    """Formatos de mods diferentes viram a mesma estrutura."""
    receita = interpretar_receita("a:teste", dados)
    assert list(receita.entradas) == entradas
    assert list(receita.saidas) == saidas


def test_material_unificado(consultas: Consultas, pasta: Path) -> None:
    """Um material repetido entre mods leva ao item que o modpack usa."""
    config = pasta / "atm10/config/almostunified"
    (config / "unification").mkdir(parents=True)
    (config / "placeholders.json").write_text('{"material": ["iron"]}')
    (config / "unification/materials.json").write_text(
        '{"mod_priorities": ["minecraft", "outro"], "tags": ["c:ingots/{material}"]}'
    )
    tag = pasta / "atm10/kubejs/data/c/tags/item/ingots/iron.json"
    tag.parent.mkdir(parents=True)
    tag.write_text('{"values": ["outro:iron_ingot"]}')
    assert consultas.para_que_serve("outro:iron_ingot")["item"] == "minecraft:iron_ingot"


def test_condicoes() -> None:
    """Condições conhecidas são avaliadas; as demais são aceitas."""
    carregado = {"type": "neoforge:mod_loaded", "modid": "x"}
    negado = {"type": "neoforge:not", "value": carregado}
    ou = {"type": "neoforge:or", "values": [carregado, {"type": "outra"}]}
    assert condicoes_atendidas({"neoforge:conditions": [carregado]}, {"x"})
    assert not condicoes_atendidas({"neoforge:conditions": [carregado]}, set())
    assert not condicoes_atendidas({"neoforge:conditions": [negado]}, {"x"})
    assert condicoes_atendidas({"neoforge:conditions": [ou]}, set())


def test_filtro_por_mod_nao_vira_lista_de_itens() -> None:
    """Uma exigência "deste mod" não pode ser dada como cumprida por qualquer item da tag."""
    filtro = "and(item_tag(minecraft:logs)mod(outro))"
    item = {"id": "ftbfiltersystem:smart_filter", "components": {"ftbfiltersystem:filter": filtro}}
    tarefa = _tarefa({"id": "1", "type": "item", "item": item})
    assert (tarefa.itens, tarefa.tags, tarefa.filtro) == ([], [], filtro)
