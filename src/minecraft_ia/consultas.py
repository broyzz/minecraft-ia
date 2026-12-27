"""Junta os leitores e monta as respostas entregues à IA."""

from collections import Counter
from datetime import datetime
from typing import Any

from .jogador import Jogador, ler_conquistas, ler_jogador, ler_tempo
from .mapa import LeitorMapa, Recipiente, separar_por_dono
from .missoes import (
    Livro,
    Missao,
    Progresso,
    Tarefa,
    disponivel,
    ler_livro,
    ler_progresso,
    tarefas_pendentes,
)
from .mundos import Mundo, escolher_mundo, listar_mundos

_LIMITE_MAXIMO = 300


class Consultas:
    """Responde perguntas sobre o mundo escolhido, sempre a partir do save atual."""

    def __init__(self, filtro: str = "") -> None:
        self._padrao = filtro
        self._filtro = filtro
        self._mapa = LeitorMapa()
        self._livros: dict[str, Livro] = {}

    # Apoio

    def _mundo(self) -> Mundo:
        return escolher_mundo(self._filtro)

    def _livro(self, mundo: Mundo) -> Livro:
        chave = str(mundo.instancia)
        if chave not in self._livros:
            self._livros[chave] = ler_livro(mundo.instancia)
        return self._livros[chave]

    @staticmethod
    def _cabecalho(mundo: Mundo) -> dict[str, Any]:
        salvo = datetime.fromtimestamp(mundo.salvo_em)
        minutos = max(0, round((datetime.now() - salvo).total_seconds() / 60))
        return {
            "mundo": mundo.nome,
            "modpack": mundo.modpack,
            "salvo_em": salvo.strftime("%d/%m/%Y %H:%M"),
            "minutos_desde_o_salvamento": minutos,
        }

    def _recipientes(
        self, mundo: Mundo, jogador: Jogador
    ) -> tuple[list[Recipiente], list[Recipiente], int]:
        resultado = self._mapa.ler(mundo.save)
        base, talvez = separar_por_dono(resultado.recipientes, jogador.renascimento)
        return base, talvez, resultado.falhas

    def _estoque(self, mundo: Mundo, jogador: Jogador) -> Counter[str]:
        base, _, _ = self._recipientes(mundo, jogador)
        total: Counter[str] = Counter()
        for itens in [*jogador.carregados.values(), *(r.itens for r in base)]:
            total.update(itens)
        return total

    # Consultas

    def mundos(self) -> dict[str, Any]:
        """Lista os mundos do computador e mostra qual está em uso."""
        return {
            "em_uso": self._cabecalho(self._mundo()),
            "mundos": [self._cabecalho(m) for m in listar_mundos()],
        }

    def selecionar(self, filtro: str) -> dict[str, Any]:
        """Troca o mundo consultado; vazio volta ao mundo padrão."""
        filtro = filtro.strip() or self._padrao
        mundo = escolher_mundo(filtro)
        self._filtro = filtro
        return {"em_uso": self._cabecalho(mundo)}

    def situacao(self) -> dict[str, Any]:
        """Resume o momento atual do jogador."""
        mundo = self._mundo()
        jogador = ler_jogador(mundo.save)
        tempo = ler_tempo(mundo.save, jogador.uuid)
        livro, progresso = self._livro(mundo), ler_progresso(mundo.save, jogador.uuid)
        conquistas = ler_conquistas(mundo.save, jogador.uuid)
        return {
            **self._cabecalho(mundo),
            "versao_minecraft": tempo.versao,
            "dia_do_mundo": tempo.dia,
            "horas_jogadas": tempo.horas_jogadas,
            "mortes": tempo.mortes,
            "dimensao": jogador.dimensao,
            "posicao": jogador.posicao,
            "ponto_de_renascimento": jogador.renascimento,
            "vida": jogador.vida,
            "fome": jogador.fome,
            "nivel_xp": jogador.nivel,
            "modo_de_jogo": jogador.modo,
            "itens_carregados": {k: dict(v) for k, v in jogador.carregados.items()},
            "missoes_concluidas": len(progresso.concluidos & livro.missoes.keys()),
            "missoes_no_modpack": len(livro.missoes),
            "conquistas_concluidas": len(conquistas),
            "conquistas_recentes": [ident for _, ident in conquistas[:10]],
        }

    def itens(self, busca: str = "", limite: int = 150) -> dict[str, Any]:
        """Soma os itens do jogador e mostra onde estão."""
        mundo = self._mundo()
        jogador = ler_jogador(mundo.save)
        base, talvez, falhas = self._recipientes(mundo, jogador)
        lugares: list[tuple[str, Counter[str]]] = list(jogador.carregados.items())
        lugares += [(f"{r.bloco} em {r.x}, {r.y}, {r.z} ({r.dimensao})", r.itens) for r in base]
        termo = busca.casefold().strip().replace(" ", "_")
        total: Counter[str] = Counter()
        onde: dict[str, list[str]] = {}
        for lugar, itens in lugares:
            for item, quantidade in itens.items():
                if termo in item:
                    total[item] += quantidade
                    onde.setdefault(item, []).append(f"{lugar}: {quantidade}")
        limite = max(1, min(limite, _LIMITE_MAXIMO))
        # Sem busca a lista é longa; o lugar de cada item só aparece em buscas.
        mostrar = [
            {"item": i, "quantidade": q, **({"onde": onde[i][:10]} if termo else {})}
            for i, q in total.most_common(limite)
        ]
        incertos = [r for r in talvez if any(termo in item for item in r.itens)]
        return {
            **self._cabecalho(mundo),
            "tipos_encontrados": len(total),
            "itens": mostrar,
            "talvez_do_jogador": [_resumir(r, termo) for r in incertos[:15]],
            "partes_do_mapa_nao_lidas": falhas,
        }

    def baus(self, limite: int = 40) -> dict[str, Any]:
        """Lista os recipientes da base e o conteúdo de cada um."""
        mundo = self._mundo()
        jogador = ler_jogador(mundo.save)
        base, _, _ = self._recipientes(mundo, jogador)
        base.sort(key=lambda r: r.distancia(jogador.posicao[0], jogador.posicao[2]))
        limite = max(1, min(limite, _LIMITE_MAXIMO))
        return {
            **self._cabecalho(mundo),
            "recipientes_com_itens": len(base),
            "recipientes": [_resumir(r) for r in base[:limite]],
        }

    def capitulos(self) -> dict[str, Any]:
        """Mostra o avanço em cada capítulo do livro de missões."""
        mundo = self._mundo()
        livro, progresso = self._missoes(mundo)
        contagem: dict[str, Counter[str]] = {n: Counter() for n in livro.capitulos.values()}
        for missao in livro.missoes.values():
            contagem[missao.capitulo].update(
                total=1,
                feitas=missao.ident in progresso.concluidos,
                disponiveis=disponivel(missao, progresso),
            )
        return {
            **self._cabecalho(mundo),
            "capitulos": [
                {
                    "capitulo": nome,
                    "feitas": c["feitas"],
                    "disponiveis": c["disponiveis"],
                    "total": c["total"],
                }
                for nome, c in contagem.items()
                if c["total"]
            ],
            "arquivos_nao_lidos": livro.falhas,
        }

    def missoes_disponiveis(
        self, busca: str = "", capitulo: str = "", limite: int = 40
    ) -> dict[str, Any]:
        """Lista as missões que podem ser feitas agora, das mais próximas de concluir."""
        mundo = self._mundo()
        livro, progresso = self._missoes(mundo)
        estoque = self._estoque(mundo, ler_jogador(mundo.save))
        termo, filtro = busca.casefold().strip(), capitulo.casefold().strip()
        achadas: list[tuple[float, Missao]] = []
        for missao in livro.missoes.values():
            textos = [
                missao.titulo,
                missao.subtitulo,
                *(i for t in missao.tarefas for i in t.itens),
            ]
            if (
                disponivel(missao, progresso)
                and filtro in missao.capitulo.casefold()
                and termo in " ".join(textos).casefold()
            ):
                achadas.append((_prontidao(missao, progresso, estoque), missao))
        # No empate, vêm antes os capítulos em que o jogador já avançou mais.
        avanco = _avanco_por_capitulo(livro, progresso)
        achadas.sort(key=lambda par: (-par[0], -avanco[par[1].capitulo]))
        limite = max(1, min(limite, _LIMITE_MAXIMO))
        return {
            **self._cabecalho(mundo),
            "total_encontrado": len(achadas),
            "missoes": [
                {
                    "id": m.ident,
                    "titulo": m.titulo,
                    "capitulo": m.capitulo,
                    "opcional": m.opcional,
                    "prontidao": round(nota, 2),
                    "falta": [
                        _descrever(t, progresso, estoque) for t in tarefas_pendentes(m, progresso)
                    ],
                }
                for nota, m in achadas[:limite]
            ],
        }

    def detalhe_missao(self, busca: str) -> dict[str, Any]:
        """Mostra descrição, exigências e ligações de uma missão."""
        mundo = self._mundo()
        livro, progresso = self._missoes(mundo)
        estoque = self._estoque(mundo, ler_jogador(mundo.save))
        termo = busca.casefold().strip()
        missao = livro.missoes.get(busca.strip().upper())
        achadas = (
            [missao]
            if missao
            else [m for m in livro.missoes.values() if termo and termo in m.titulo.casefold()]
        )
        achadas.sort(key=lambda m: len(m.titulo))

        def ligacao(ident: str) -> dict[str, Any]:
            outra = livro.missoes.get(ident)
            return {
                "id": ident,
                "titulo": outra.titulo if outra else livro.capitulos.get(ident, "Outra tarefa"),
                "feita": ident in progresso.concluidos,
            }

        return {
            **self._cabecalho(mundo),
            "total_encontrado": len(achadas),
            "missoes": [
                {
                    "id": m.ident,
                    "titulo": m.titulo,
                    "subtitulo": m.subtitulo,
                    "capitulo": m.capitulo,
                    "descricao": m.descricao,
                    "concluida": m.ident in progresso.concluidos,
                    "disponivel": disponivel(m, progresso),
                    "tarefas": [_descrever(t, progresso, estoque) for t in m.tarefas],
                    "depende_de": [ligacao(d) for d in m.dependencias],
                    "libera": [
                        ligacao(o.ident)
                        for o in livro.missoes.values()
                        if m.ident in o.dependencias
                    ],
                }
                for m in achadas[:5]
            ],
        }

    def _missoes(self, mundo: Mundo) -> tuple[Livro, Progresso]:
        livro = self._livro(mundo)
        if not livro.missoes:
            raise LookupError(f"O modpack {mundo.modpack} não usa o FTB Quests.")
        return livro, ler_progresso(mundo.save, ler_jogador(mundo.save).uuid)


def _resumir(recipiente: Recipiente, termo: str = "") -> dict[str, Any]:
    itens = [(i, q) for i, q in recipiente.itens.most_common() if termo in i]
    return {
        "bloco": recipiente.bloco,
        "dimensao": recipiente.dimensao,
        "posicao": (recipiente.x, recipiente.y, recipiente.z),
        "itens": dict(itens[:60]),
        "tipos_omitidos": max(0, len(itens) - 60),
    }


def _descrever(tarefa: Tarefa, progresso: Progresso, estoque: Counter[str]) -> dict[str, Any]:
    descricao: dict[str, Any] = {"tipo": tarefa.tipo}
    if tarefa.itens:
        descricao["aceita"] = tarefa.itens[:12]
    if tarefa.tags:
        descricao["aceita_tags"] = tarefa.tags[:12]
    if tarefa.detalhe:
        descricao["alvo"] = tarefa.detalhe
    descricao["precisa"] = tarefa.quantidade
    if tarefa.itens:
        descricao["tem"] = tarefa.possuidos(estoque)
    if tarefa.ident in progresso.concluidos:
        descricao["concluida"] = True
    elif tarefa.ident in progresso.parciais:
        descricao["ja_registrado"] = progresso.parciais[tarefa.ident]
    return descricao


def _avanco_por_capitulo(livro: Livro, progresso: Progresso) -> dict[str, float]:
    """Calcula, de 0 a 1, quanto de cada capítulo já foi feito."""
    total = Counter(m.capitulo for m in livro.missoes.values())
    feitas = Counter(m.capitulo for m in livro.missoes.values() if m.ident in progresso.concluidos)
    return {capitulo: feitas[capitulo] / total[capitulo] for capitulo in total}


def _prontidao(missao: Missao, progresso: Progresso, estoque: Counter[str]) -> float:
    """Calcula, de 0 a 1, quanto das exigências o jogador já tem."""
    pendentes = tarefas_pendentes(missao, progresso)
    if not pendentes:
        return 0.0
    partes = [min(1.0, t.possuidos(estoque) / max(1, t.quantidade)) for t in pendentes]
    return sum(partes) / len(partes)
