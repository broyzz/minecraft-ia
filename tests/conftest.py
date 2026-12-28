"""Cria um mundo de Minecraft falso, no mesmo formato do ATM10."""

import gzip
import json
import struct
import zipfile
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest

UUID = "00000000-0000-0000-0000-000000000001"
MISSAO_FEITA = "00000000000000A1"
MISSAO_LIVRE = "00000000000000A2"
MISSAO_PRESA = "00000000000000A3"


@dataclass(frozen=True)
class Longo:
    """Marca um número que deve ser gravado com 64 bits."""

    valor: int


def _texto(valor: str) -> bytes:
    bruto = valor.encode()
    return struct.pack(">H", len(bruto)) + bruto


def codificar(valor: Any) -> tuple[int, bytes]:
    """Converte um valor Python em tipo e conteúdo NBT."""
    if isinstance(valor, Longo):
        return 4, struct.pack(">q", valor.valor)
    if isinstance(valor, int):
        return 3, struct.pack(">i", valor)
    if isinstance(valor, float):
        return 6, struct.pack(">d", valor)
    if isinstance(valor, str):
        return 8, _texto(valor)
    if isinstance(valor, tuple):
        return 11, struct.pack(f">i{len(valor)}i", len(valor), *valor)
    if isinstance(valor, list):
        filhos = [codificar(v) for v in valor]
        tipo = filhos[0][0] if filhos else 0
        return 9, struct.pack(">bi", tipo, len(filhos)) + b"".join(f[1] for f in filhos)
    partes = b""
    for nome, filho in valor.items():
        tipo, conteudo = codificar(filho)
        partes += struct.pack(">b", tipo) + _texto(nome) + conteudo
    return 10, partes + b"\x00"


def nbt(valor: dict[str, Any]) -> bytes:
    """Monta um arquivo NBT completo, sem compactação."""
    return b"\x0a\x00\x00" + codificar(valor)[1]


def gravar_nbt(caminho: Path, valor: dict[str, Any]) -> None:
    """Grava um arquivo NBT compactado."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(gzip.compress(nbt(valor)))


def gravar_regiao(caminho: Path, chunks: list[dict[str, Any]]) -> None:
    """Grava um arquivo de região com os chunks informados."""
    cabecalho, corpo = bytearray(8192), b""
    for indice, chunk in enumerate(chunks):
        dados = zlib.compress(nbt(chunk))
        bloco = struct.pack(">IB", len(dados) + 1, 2) + dados
        bloco += b"\x00" * (-len(bloco) % 4096)
        setor = 2 + len(corpo) // 4096
        cabecalho[indice * 4 : indice * 4 + 4] = setor.to_bytes(3, "big") + b"\x01"
        corpo += bloco
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_bytes(bytes(cabecalho) + corpo)


def pilha(ident: str, count: int, slot: int = 0) -> dict[str, Any]:
    """Cria uma pilha de itens."""
    return {"id": ident, "count": count, "Slot": slot}


def bloco(ident: str, x: int, z: int, **dados: Any) -> dict[str, Any]:
    """Cria um bloco com dados próprios."""
    return {"id": ident, "x": x, "y": 70, "z": z, **dados}


def _gravar_missoes(instancia: Path, save: Path) -> None:
    quests = instancia / "config/ftbquests/quests"
    (quests / "chapters").mkdir(parents=True)
    (quests / "lang").mkdir()
    (quests / "chapters/inicio.snbt").write_text(
        f"""{{
	id: "00000000000000C1"
	quests: [
		{{ id: "{MISSAO_FEITA}", tasks: [{{ id: "B1", type: "checkmark" }}] }}
		{{
			dependencies: ["{MISSAO_FEITA}"]
			id: "{MISSAO_LIVRE}"
			tasks: [{{
				count: 100L
				id: "B2"
				item: {{ count: 1, id: "minecraft:iron_ingot" }}
				type: "item"
			}}]
			x: -1.5d
		}}
		{{
			dependencies: ["{MISSAO_LIVRE}"]
			id: "{MISSAO_PRESA}"
			tasks: [{{
				id: "B3"
				item: {{ components: {{ "ftbfiltersystem:filter":
					"or(item(a:um)item(a:dois)item_tag(c:gems))" }}
                    id: "ftbfiltersystem:smart_filter" }}
				type: "item"
			}}]
		}}
	]
}}
""",
        "utf-8",
    )
    (quests / "lang/en_us.snbt").write_text(
        f"""{{
	chapter.00000000000000C1.title: "&aGetting Started"
	quest.{MISSAO_LIVRE}.quest_desc: ["Smelt &7Iron&r \\\\& more.\\\\n", "Good luck!"]
	quest.{MISSAO_LIVRE}.title: "&lIron&r Age"
}}
""",
        "utf-8",
    )
    (save / "ftbquests").mkdir()
    (save / f"ftbquests/{UUID}.snbt").write_text(
        f"{{\n\ttask_progress: {{\n\t\t{'B2'.zfill(16)}: 5L\n\t}}\n"
        f"\tcompleted: {{\n\t\t{MISSAO_FEITA}: 1798000000000L\n\t}}\n}}\n",
        "utf-8",
    )


def _gravar_mod(instancia: Path) -> None:
    """Cria um mod com receitas, tags, nomes e guias."""

    def bancada(resultado: str, ingrediente: dict[str, str], **extra: Any) -> dict[str, Any]:
        return {
            "type": "minecraft:crafting_shaped",
            "pattern": ["##", " X"],
            "key": {"#": ingrediente, "X": {"item": "minecraft:diamond"}},
            "result": {"id": resultado, "count": 2},
            **extra,
        }

    ausente = {"neoforge:conditions": [{"type": "neoforge:mod_loaded", "modid": "ausente"}]}
    arquivos: dict[str, Any] = {
        "META-INF/neoforge.mods.toml": '[[mods]]\nmodId = "maquinas"\n',
        "data/maquinas/recipe/prensa.json": bancada("maquinas:prensa", {"tag": "c:ingots"}),
        "data/maquinas/recipe/extra.json": bancada(
            "maquinas:extra", {"item": "minecraft:dirt"}, **ausente
        ),
        "data/c/tags/item/ingots.json": {"values": ["#c:ingots/iron", {"id": "a:ouro"}]},
        "data/c/tags/item/ingots/iron.json": {"values": ["minecraft:iron_ingot"]},
        "assets/maquinas/lang/en_us.json": {
            "block.maquinas.prensa": "Iron Press",
            "maquinas.ponder.prensa.header": "Using the Press",
            "maquinas.ponder.prensa.text_1": "Needs rotation",
            "livro.texto": "The $(item)Press/$ makes plates.",
        },
        "assets/maquinas/patchouli_books/guia/en_us/entries/inicio.json": {
            "name": "First Steps",
            "pages": [{"type": "text", "text": "livro.texto"}, "maquinas:prensa"],
        },
        "assets/maquinas/ae2guide/redes.md": "---\ntitle: x\n---\n# Networks\n\nUse <b>cables</b>.",
    }
    (instancia / "mods").mkdir()
    with zipfile.ZipFile(instancia / "mods/maquinas.jar", "w") as mod:
        for nome, conteudo in arquivos.items():
            mod.writestr(nome, conteudo if isinstance(conteudo, str) else json.dumps(conteudo))


@pytest.fixture(autouse=True)
def casa(tmp_path_factory: pytest.TempPathFactory, monkeypatch: pytest.MonkeyPatch) -> None:
    """Evita que os testes usem a base de receitas do usuário."""
    pasta_da_casa = tmp_path_factory.mktemp("casa")
    monkeypatch.setattr(Path, "home", lambda: pasta_da_casa)


@pytest.fixture
def pasta(tmp_path: Path) -> Path:
    """Pasta de instâncias com um modpack e um mundo."""
    instancia = tmp_path / "atm10"
    save = instancia / "saves/Teste"
    gravar_nbt(
        save / "level.dat",
        {"Data": {"DayTime": Longo(24_000 * 7 + 5), "Version": {"Name": "1.21.1"}}},
    )
    gravar_nbt(
        save / f"playerdata/{UUID}.dat",
        {
            "Pos": [10.4, 70.0, -5.6],
            "Dimension": "minecraft:overworld",
            "Health": 20.0,
            "foodLevel": 18,
            "XpLevel": 12,
            "playerGameType": 0,
            "SpawnX": 0,
            "SpawnY": 70,
            "SpawnZ": 0,
            "SpawnDimension": "minecraft:overworld",
            "Inventory": [
                pilha("minecraft:iron_ingot", 4),
                pilha("minecraft:iron_helmet", 1, 103),
            ],
            "EnderItems": [pilha("minecraft:diamond", 3)],
        },
    )
    gravar_nbt(
        save / "data/sophisticatedbackpacks.dat",
        {
            "data": {
                "backpackContents": [
                    {"contents": {"inventory": {"Items": [pilha("minecraft:iron_ingot", 6)]}}}
                ]
            }
        },
    )
    (save / "stats").mkdir()
    (save / f"stats/{UUID}.json").write_text(
        json.dumps(
            {"stats": {"minecraft:custom": {"minecraft:play_time": 108_000, "minecraft:deaths": 2}}}
        )
    )
    (save / "advancements").mkdir()
    (save / f"advancements/{UUID}.json").write_text(
        json.dumps(
            {
                "minecraft:story/root": {"done": True, "criteria": {"a": "2026-12-01"}},
                "minecraft:recipes/misc/x": {"done": True, "criteria": {"a": "2026-12-02"}},
                "minecraft:story/end": {"done": False},
                "DataVersion": 3955,
            }
        )
    )
    bau = {
        "storageWrapper": {
            "contents": {
                "inventory": {"Items": [pilha("minecraft:iron_ingot", 90)]},
                "upgradeInventory": {"Items": [pilha("a:melhoria", 1)]},
            },
            "renderInfo": {"upgradeItems": [pilha("a:melhoria", 1)]},
        }
    }
    gravar_regiao(
        save / "region/r.0.0.mca",
        [
            {
                "block_entities": [
                    bloco("sophisticatedstorage:chest", 5, 5, **bau),
                    bloco("lootr:decorated_pot", 7, 7, item=pilha("a:vaso", 1)),
                    bloco("easy_villagers:trader", 6, 6, Villager={"o": pilha("a:troca", 9)}),
                ],
                "InhabitedTime": Longo(100_000),
            },
            {
                "InhabitedTime": Longo(50_000),
                "block_entities": [
                    bloco("minecraft:chest", 400, 400, Items=[pilha("a:incerto", 1)])
                ],
            },
            {
                "InhabitedTime": Longo(10),
                "block_entities": [
                    bloco("minecraft:chest", 500, 500, Items=[pilha("a:estrutura", 1)])
                ],
            },
        ],
    )
    _gravar_missoes(instancia, save)
    _gravar_mod(instancia)
    return tmp_path
