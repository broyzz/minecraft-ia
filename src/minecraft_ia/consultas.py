"""Junta os leitores e monta as respostas entregues à IA."""

import contextlib
import json
from collections import Counter
from dataclasses import asdict
from datetime import datetime
from pathlib import Path
from typing import Any

from .catalogo import Catalogo
from .configuracao import NaoConfigurado, carregar, configurar, mundo_configurado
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
from .receitas import Receita

_LIMITE_MAXIMO = 300
_ESPERA_DO_CATALOGO = 30
_MAXIMO_DO_GUIA = 12_000
_PERGUNTAS = (
    "O minecraft-ia ainda não foi configurado. Faça estas perguntas ao jogador, em uma só "
    "mensagem, e espere a resposta: (1) qual é a pasta do modpack, a que contém 'mods' e "
    "'saves', oferecendo os modpacks encontrados; (2) qual mundo usar, ou sempre o último "
    "jogado; (3) qual é o objetivo ou estilo dele, como tecnologia, magia, exploração ou "
    "terminar as missões; (4) quanta experiência ele tem com modpacks. Só a pasta é "
    "obrigatória. Não escolha por ele. Depois chame configurar e responda ao pedido original."
)


class Consultas:
    """Responde perguntas sobre o mundo escolhido, sempre a partir do save atual."""

    def __init__(self) -> None:
        # Mundo consultado só nesta sessão; None usa o da configuração.
        self._temporario: str | None = None
        self._mapa = LeitorMapa()
        self._livros: dict[str, Livro] = {}
        self._catalogos: dict[str, Catalogo] = {}

    # Apoio

    def _mundo(self) -> Mundo:
        # Lida a cada consulta: outra sessão pode ter mudado a configuração.
        configuracao = carregar()
        if configuracao is None:
            raise NaoConfigurado(_mensagem_de_configuracao())
        if self._temporario is not None:
            return escolher_mundo(self._temporario, self._conhecidos())
        return mundo_configurado(configuracao)

    @staticmethod
    def _conhecidos() -> list[Mundo]:
        """Mundos dos launchers conhecidos e do modpack configurado, sem repetição."""
        mundos = {m.save.resolve(): m for m in listar_mundos()}
        if configuracao := carregar():
            mundos |= {m.save.resolve(): m for m in listar_mundos([Path(configuracao.pasta)])}
        return sorted(mundos.values(), key=lambda mundo: mundo.salvo_em, reverse=True)

    def _livro(self, mundo: Mundo) -> Livro:
        chave = str(mundo.instancia)
        if chave not in self._livros:
            self._livros[chave] = ler_livro(mundo.instancia)
        return self._livros[chave]

    def _catalogo(self, mundo: Mundo) -> Catalogo:
        chave = str(mundo.instancia)
        if chave not in self._catalogos:
            self._catalogos[chave] = Catalogo(mundo.instancia)
        return self._catalogos[chave]

    def _catalogo_pronto(self, mundo: Mundo) -> Catalogo:
        catalogo = self._catalogo(mundo)
        catalogo.preparar(_ESPERA_DO_CATALOGO)
        return catalogo

    def adiantar_catalogo(self) -> None:
        """Começa a ler receitas e guias em segundo plano, antes da primeira pergunta."""
        # Uma falha aqui não impede o servidor de ligar; ela reaparece na consulta.
        with contextlib.suppress(LookupError, OSError):
            self._catalogo(self._mundo()).preparar()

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

    @staticmethod
    def _perfil() -> dict[str, str]:
        configuracao = carregar()
        if configuracao is None:
            return {}
        return {"objetivo": configuracao.objetivo, "experiencia": configuracao.experiencia}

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
            "mundos": [self._cabecalho(m) for m in self._conhecidos()],
        }

    def selecionar(self, filtro: str) -> dict[str, Any]:
        """Troca o mundo consultado só nesta sessão; vazio volta ao configurado."""
        filtro = filtro.strip()
        if filtro:
            escolher_mundo(filtro, self._conhecidos())
        self._temporario = filtro or None
        return {"em_uso": self._cabecalho(self._mundo())}

    def ver_configuracao(self) -> dict[str, Any]:
        """Mostra a configuração guardada ou o que falta perguntar ao jogador."""
        configuracao = carregar()
        if configuracao is None:
            return {
                "configurado": False,
                "o_que_fazer": _PERGUNTAS,
                "modpacks_encontrados": _modpacks_encontrados(),
            }
        return {"configurado": True, **asdict(configuracao)}

    def configurar(
        self,
        pasta: str | None = None,
        mundo: str | None = None,
        objetivo: str | None = None,
        experiencia: str | None = None,
    ) -> dict[str, Any]:
        """Guarda as respostas do jogador e já começa a ler o modpack."""
        nova = configurar(pasta, mundo, objetivo, experiencia)
        self._temporario = None
        self.adiantar_catalogo()
        return {
            "configurado": True,
            **asdict(nova),
            "em_uso": self._cabecalho(self._mundo()),
            "aviso": "Guardado para todas as sessões. Não pergunte de novo.",
        }

    def situacao(self) -> dict[str, Any]:
        """Resume o momento atual do jogador."""
        mundo = self._mundo()
        jogador = ler_jogador(mundo.save)
        tempo = ler_tempo(mundo.save, jogador.uuid)
        livro, progresso = self._livro(mundo), ler_progresso(mundo.save, jogador.uuid)
        conquistas = ler_conquistas(mundo.save, jogador.uuid)
        return {
            **self._cabecalho(mundo),
            "perfil_do_jogador": self._perfil(),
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
        avaliador = _Avaliador(progresso, estoque, self._catalogo(mundo))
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
                achadas.append((avaliador.prontidao(missao), missao))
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
                    "falta": [_descrever(t, avaliador) for t in tarefas_pendentes(m, progresso)],
                }
                for nota, m in achadas[:limite]
            ],
        }

    def detalhe_missao(self, busca: str) -> dict[str, Any]:
        """Mostra descrição, exigências e ligações de uma missão."""
        mundo = self._mundo()
        livro, progresso = self._missoes(mundo)
        estoque = self._estoque(mundo, ler_jogador(mundo.save))
        avaliador = _Avaliador(progresso, estoque, self._catalogo(mundo))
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
                    "tarefas": [_descrever(t, avaliador) for t in m.tarefas],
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

    def como_fazer(self, busca: str, limite: int = 6) -> dict[str, Any]:
        """Mostra as receitas de um item e o que falta para cada uma."""
        mundo = self._mundo()
        catalogo = self._catalogo_pronto(mundo)
        item, outros = _escolher_item(catalogo, busca)
        estoque = self._estoque(mundo, ler_jogador(mundo.save))
        abertas: dict[tuple[str, ...], list[str]] = {}
        avaliadas = []
        for receita in catalogo.que_produzem(item):
            sobra, faltas, ingredientes = Counter(estoque), 0.0, []
            for parte in receita.entradas:
                if parte.opcoes not in abertas:
                    abertas[parte.opcoes] = catalogo.opcoes_reais(parte)
                aceitos = abertas[parte.opcoes]
                descricao: dict[str, Any] = {
                    "aceita": list(parte.opcoes[:8]),
                    "precisa": parte.quantidade,
                }
                if not parte.opcoes[0].startswith("fluido:"):
                    # O mesmo item não pode contar duas vezes na mesma receita.
                    tem = {i: sobra[i] for i in aceitos if sobra[i]}
                    descricao["tem"] = dict(list(tem.items())[:8])
                    restante = parte.quantidade
                    for nome, quantidade in tem.items():
                        usado = min(restante, quantidade)
                        sobra[nome] -= usado
                        restante -= usado
                    descricao["falta"] = restante
                    faltas += restante / parte.quantidade
                    if parte.opcoes[0].startswith("#") and not tem:
                        descricao["exemplos"] = aceitos[:5]
                ingredientes.append(descricao)
            avaliadas.append((_ordem(receita, item, faltas), receita, ingredientes))
        avaliadas.sort(key=lambda tripla: tripla[0])
        limite = max(1, min(limite, 30))
        return {
            **self._cabecalho(mundo),
            **catalogo.situacao(),
            "item": item,
            "nome": catalogo.nome(item),
            "tem": estoque[item],
            "total_de_receitas": len(avaliadas),
            "receitas": [
                {
                    "id": receita.ident,
                    "tipo": receita.tipo,
                    "produz": [
                        {"item": catalogo.preferido(p.opcoes[0]), "quantidade": p.quantidade}
                        for p in receita.saidas
                    ],
                    "ingredientes": ingredientes,
                    **_detalhes(receita),
                }
                for _, receita, ingredientes in avaliadas[:limite]
            ],
            "outros_itens_parecidos": outros,
        }

    def para_que_serve(self, busca: str, mod: str = "", limite: int = 60) -> dict[str, Any]:
        """Lista o que dá para produzir com um item."""
        mundo = self._mundo()
        catalogo = self._catalogo_pronto(mundo)
        item, outros = _escolher_item(catalogo, busca)
        usos: dict[str, dict[str, Any]] = {}
        filtro = mod.casefold().strip().replace(" ", "")
        for receita in catalogo.que_usam(item):
            for parte in receita.saidas:
                produto = parte.opcoes[0]
                if produto != item and filtro in produto.split(":")[0].replace("_", ""):
                    uso = usos.setdefault(produto, {"produz": produto, "tipos": []})
                    if receita.tipo not in uso["tipos"]:
                        uso["tipos"].append(receita.tipo)
        por_mod = Counter(produto.split(":")[0] for produto in usos)
        limite = max(1, min(limite, _LIMITE_MAXIMO))
        return {
            **self._cabecalho(mundo),
            **catalogo.situacao(),
            "item": item,
            "nome": catalogo.nome(item),
            "total_de_usos": len(usos),
            "usos_por_mod": dict(por_mod.most_common(40)),
            "usos": list(usos.values())[:limite],
            "outros_itens_parecidos": outros,
        }

    def buscar_guias(self, busca: str, mod: str = "", limite: int = 8) -> dict[str, Any]:
        """Procura nos guias que vêm dentro dos mods."""
        catalogo = self._catalogo_pronto(self._mundo())
        return {"paginas": catalogo.buscar_guias(busca, mod, max(1, min(limite, 25)))}

    def ler_guia(self, ident: str) -> dict[str, Any]:
        """Devolve o texto de uma página de guia."""
        pagina = self._catalogo_pronto(self._mundo()).pagina(ident)
        if pagina is None:
            raise LookupError(f"Não existe a página '{ident}'. Use buscar_guias para achar o id.")
        cortado = len(pagina["texto"]) > _MAXIMO_DO_GUIA
        return {**pagina, "texto": pagina["texto"][:_MAXIMO_DO_GUIA], "cortado": cortado}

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


def _modpacks_encontrados() -> list[dict[str, Any]]:
    """Modpacks achados nos launchers conhecidos, do mais recente ao mais antigo."""
    modpacks: dict[Path, dict[str, Any]] = {}
    for mundo in listar_mundos():
        dados = modpacks.setdefault(
            mundo.instancia,
            {"modpack": mundo.modpack, "pasta": str(mundo.instancia), "mundos": []},
        )
        dados["mundos"].append(mundo.nome)
    return list(modpacks.values())


def _mensagem_de_configuracao() -> str:
    encontrados = json.dumps(_modpacks_encontrados(), ensure_ascii=False)
    return f"{_PERGUNTAS} Modpacks encontrados: {encontrados}"


class _Avaliador:
    """Compara exigências de missões com os itens do jogador."""

    def __init__(self, progresso: Progresso, estoque: Counter[str], catalogo: Catalogo) -> None:
        self.progresso = progresso
        self._estoque = estoque
        self._catalogo = catalogo if catalogo.pronto() else None
        self._tags: dict[str, list[str]] = {}

    def possuidos(self, tarefa: Tarefa) -> int | None:
        """Quantos itens aceitos o jogador tem; None se não der para saber."""
        aceitos = set(tarefa.itens)
        if tarefa.tags and self._catalogo is None:
            return self._somar(aceitos) or None
        for tag in tarefa.tags:
            if tag not in self._tags and self._catalogo is not None:
                self._tags[tag] = self._catalogo.itens_da_tag(tag)
            aceitos.update(self._tags[tag])
        return self._somar(aceitos) if tarefa.itens or tarefa.tags else None

    def _somar(self, itens: set[str]) -> int:
        return sum(self._estoque[item] for item in itens)

    def prontidao(self, missao: Missao) -> float:
        """Calcula, de 0 a 1, quanto das exigências o jogador já tem."""
        pendentes = tarefas_pendentes(missao, self.progresso)
        if not pendentes:
            return 0.0
        partes = [min(1.0, (self.possuidos(t) or 0) / max(1, t.quantidade)) for t in pendentes]
        return sum(partes) / len(partes)


def _descrever(tarefa: Tarefa, avaliador: _Avaliador) -> dict[str, Any]:
    descricao: dict[str, Any] = {"tipo": tarefa.tipo}
    if tarefa.itens:
        descricao["aceita"] = tarefa.itens[:12]
    if tarefa.tags:
        descricao["aceita_tags"] = tarefa.tags[:12]
    if tarefa.filtro:
        descricao["aceita_pelo_filtro"] = tarefa.filtro
    if tarefa.detalhe:
        descricao["alvo"] = tarefa.detalhe
    descricao["precisa"] = tarefa.quantidade
    tem = avaliador.possuidos(tarefa)
    if tem is not None:
        descricao["tem"] = tem
    progresso = avaliador.progresso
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


def _escolher_item(catalogo: Catalogo, busca: str) -> tuple[str, list[str]]:
    """Escolhe o item mais parecido com a busca e devolve também os próximos."""
    itens = catalogo.achar_itens(busca)
    if not itens:
        raise LookupError(
            f"Nenhum item encontrado com '{busca}'. Use o nome ou identificador em inglês."
        )
    # Quando vários mods têm o mesmo material, o modpack entrega só um deles.
    escolhido = catalogo.preferido(itens[0])
    return escolhido, [item for item in itens if item != escolhido][:15]


def _ordem(receita: Receita, item: str, faltas: float) -> tuple[bool, float, bool, int, str]:
    """Ordena: produto principal primeiro, depois a que falta menos e a mais simples."""
    principal = bool(receita.saidas) and item in receita.saidas[0].opcoes
    proporcao = faltas / max(1, len(receita.entradas))
    na_bancada = receita.tipo.startswith("minecraft:")
    return not principal, proporcao, not na_bancada, len(receita.entradas), receita.ident


def _detalhes(receita: Receita) -> dict[str, Any]:
    """Outros dados úteis: desenho na bancada, energia, tempo e condições da máquina."""
    ignorar = {"type", "category", "group", "show_notification"}
    simples = {
        chave: valor
        for chave, valor in receita.dados.items()
        if chave not in ignorar and isinstance(valor, str | int | float)
    }
    detalhes: dict[str, Any] = {"detalhes": simples} if simples else {}
    if "pattern" in receita.dados:
        detalhes["desenho"] = receita.dados["pattern"]
        detalhes["legenda"] = receita.dados.get("key", {})
    return detalhes
