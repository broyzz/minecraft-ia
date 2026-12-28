"""Guarda as respostas da primeira configuração, válidas para todas as sessões."""

import json
import os
from dataclasses import asdict, dataclass, replace
from pathlib import Path

from .mundos import Mundo, listar_mundos


@dataclass(frozen=True)
class Configuracao:
    """O que o jogador respondeu na primeira vez."""

    pasta: str
    # Vazio significa sempre o mundo salvo por último nessa pasta.
    mundo: str = ""
    objetivo: str = ""
    experiencia: str = ""


class NaoConfigurado(LookupError):
    """O jogador ainda não informou qual modpack usar."""


def arquivo_de_configuracao() -> Path:
    """Local do arquivo, fora do projeto para sobreviver a atualizações."""
    return Path.home() / ".minecraft-ia/config.json"


def carregar() -> Configuracao | None:
    """Lê a configuração; devolve None se ela não existir ou estiver danificada."""
    try:
        dados = json.loads(arquivo_de_configuracao().read_text("utf-8"))
        campos = {campo: dados.get(campo, "") for campo in Configuracao.__dataclass_fields__}
    except (OSError, ValueError, AttributeError):
        return None
    if not campos["pasta"] or not all(isinstance(valor, str) for valor in campos.values()):
        return None
    return Configuracao(**campos)


def _salvar(configuracao: Configuracao) -> None:
    arquivo = arquivo_de_configuracao()
    arquivo.parent.mkdir(parents=True, exist_ok=True)
    # Cada sessão tem o seu processo: a troca evita que outra leia um arquivo pela metade.
    temporario = arquivo.with_name(f"{arquivo.name}.{os.getpid()}.tmp")
    temporario.write_text(json.dumps(asdict(configuracao), ensure_ascii=False, indent=2), "utf-8")
    temporario.replace(arquivo)


def achar_instancia(texto: str) -> Path:
    """Encontra a pasta do modpack a partir do caminho informado pelo jogador.

    Aceita a pasta do modpack, a de fora (como no Prism) ou uma de dentro, como "mods" ou
    a pasta de um mundo.
    """
    limpo = os.path.expandvars(texto.strip().strip("\"'"))
    informada = Path(limpo).expanduser()
    if not limpo or not informada.is_absolute() or not informada.is_dir():
        raise LookupError(f"A pasta '{texto}' não existe. Peça o caminho completo ao jogador.")
    candidatas = [informada, informada / "minecraft", informada / ".minecraft"]
    candidatas += [informada / "instance", *list(informada.parents)[:2]]
    for candidata in candidatas:
        if (candidata / "saves").is_dir():
            return candidata
    raise LookupError(
        f"A pasta '{texto}' não parece ser de um modpack: falta a pasta 'saves'. "
        "Peça a pasta que contém 'mods' e 'saves'."
    )


def mundo_configurado(configuracao: Configuracao) -> Mundo:
    """Encontra o mundo escolhido na configuração."""
    mundos = [m for m in listar_mundos([Path(configuracao.pasta)]) if _na_pasta(m, configuracao)]
    if configuracao.mundo:
        mundos = [m for m in mundos if m.nome.casefold() == configuracao.mundo.casefold()]
    if not mundos:
        qual = f"o mundo '{configuracao.mundo}'" if configuracao.mundo else "nenhum mundo"
        raise LookupError(
            f"Não encontrei {qual} em {configuracao.pasta}. Pergunte ao jogador se ele mudou de "
            "modpack ou de mundo e use a ferramenta configurar."
        )
    return mundos[0]


def _na_pasta(mundo: Mundo, configuracao: Configuracao) -> bool:
    return mundo.instancia == Path(configuracao.pasta)


def configurar(
    pasta: str | None = None,
    mundo: str | None = None,
    objetivo: str | None = None,
    experiencia: str | None = None,
) -> Configuracao:
    """Valida e guarda as respostas; o que não for informado continua como estava."""
    atual = carregar()
    if pasta:
        instancia = str(achar_instancia(pasta))
        if atual is None:
            atual = Configuracao(instancia)
        elif atual.pasta != instancia:
            # O mundo antigo não existe no modpack novo.
            atual = replace(atual, pasta=instancia, mundo="")
    if atual is None:
        raise NaoConfigurado("Falta a pasta do modpack. Pergunte ao jogador.")
    nova = replace(
        atual,
        mundo=atual.mundo if mundo is None else mundo.strip(),
        objetivo=atual.objetivo if objetivo is None else objetivo.strip(),
        experiencia=atual.experiencia if experiencia is None else experiencia.strip(),
    )
    # Confere antes de salvar, para não guardar um mundo que não existe.
    mundo_configurado(nova)
    _salvar(nova)
    return nova
