# minecraft-ia

[![CI](https://github.com/broyzz/minecraft-ia/actions/workflows/ci.yml/badge.svg)](https://github.com/broyzz/minecraft-ia/actions/workflows/ci.yml)
[![Licença: MIT](https://img.shields.io/badge/licen%C3%A7a-MIT-blue.svg)](LICENSE)

Conecta o Claude ao seu mundo de Minecraft. Você pergunta "o que faço agora?" e a IA responde
depois de olhar seus itens, seus baús, sua posição, os dias de jogo e suas missões.

Funciona com o modpack que você escolher, em mundo single player. O mais testado é o **All the Mods
10** (Minecraft 1.21.1, NeoForge); em outros, algumas consultas podem ter limitações.

## Como funciona

```text
Minecraft salva o mundo  →  minecraft-ia lê os arquivos  →  Claude analisa e responde
```

O projeto é um servidor [MCP](https://modelcontextprotocol.io), um conector que dá ferramentas ao
Claude. O aplicativo do Claude liga e desliga o servidor sozinho, e cada pergunta lê o save atual.

- **Não altera o jogo:** nenhum mod é instalado e o save é somente leitura.
- **Não precisa de chave de API:** usa a sua conta do Claude, dentro dos limites do seu plano.
- **Privacidade:** a leitura é local. O resultado de cada consulta (itens, posição, missões e nome
  do mundo) é enviado ao Claude para ele responder.

| Ferramenta | O que consulta |
|---|---|
| `situacao_atual` | Dia, horas jogadas, posição, vida, itens carregados e progresso |
| `meus_itens` | Soma de inventário, mochilas e baús, com busca e localização |
| `baus_da_base` | Conteúdo de cada baú e máquina da base |
| `progresso_por_capitulo` | Missões feitas e disponíveis por mod ou etapa |
| `missoes_disponiveis` | Missões liberadas, comparadas com os seus itens |
| `detalhe_da_missao` | Texto, exigências e ligações de uma missão |
| `como_fazer` | Receitas de um item, com o que você já tem e o que falta |
| `para_que_serve` | O que dá para produzir com um item |
| `buscar_guias` e `ler_guia` | Explicações dos guias que vêm dentro dos mods |
| `listar_mundos` e `selecionar_mundo` | Mundos encontrados e troca do mundo só na sessão atual |
| `configurar` e `ver_configuracao` | Modpack, mundo e perfil guardados para todas as sessões |

## Instalação

Requisitos: Windows, [Claude para computador](https://claude.ai/download),
e [uv](https://docs.astral.sh/uv/getting-started/installation/). Se faltar o Python (3.12 ou mais
recente), o uv baixa sozinho.

1. Baixe o projeto em **Code → Download ZIP** e extraia em uma pasta definitiva, ou use o Git:

   ```powershell
   git clone https://github.com/broyzz/minecraft-ia.git
   ```

2. Feche o Claude por completo, também no ícone perto do relógio.
3. Abra a pasta do projeto e dê dois cliques em `instalar.bat`.
4. Abra o Claude.

A instalação é feita uma vez só. Ela guarda uma cópia da configuração anterior do Claude antes de
adicionar o servidor. Não mova a pasta do projeto depois; se mover, rode `instalar.bat` de novo.

## Uso

1. Jogue normalmente.
2. Antes de perguntar, aperte **Esc** no jogo: em single player, pausar salva o mundo.
3. Em uma conversa do Claude, pergunte:
   - "O que faço agora no Minecraft?"
   - "Tenho itens para começar o Create?"
   - "Como faço um Metallurgic Infuser e o que falta?"
   - "Como funciona a Mechanical Press?"
   - "Onde guardei meu ferro?"
   - "Quais missões consigo entregar com o que já tenho?"

### Receitas reais do modpack

O ATM10 remove, altera e adiciona milhares de receitas por script. Para usar as receitas e tags finais, rode
este comando no chat do jogo, com o mundo aberto e cheats permitidos:

```text
/kubejs export debug
```

O jogo recarrega os dados e grava tudo em `local/kubejs/export`, na pasta do modpack. Isso não
muda seu mundo. Rode de novo quando o modpack for atualizado; a IA avisa quando for preciso.

Sem a exportação, as receitas vêm dos arquivos dos mods e as respostas trazem um aviso.

A primeira leitura de receitas e guias leva de alguns segundos a dois minutos. O resultado fica em
`.minecraft-ia`, na sua pasta de usuário, e só é refeito quando o modpack muda.

## Configuração

Não há arquivo para editar. Na primeira pergunta, a IA pede:

1. a **pasta do modpack**, a que contém `mods` e `saves` (os modpacks encontrados já são sugeridos);
2. o **mundo**, ou sempre o último jogado;
3. seu **objetivo**, como tecnologia, magia ou exploração;
4. sua **experiência** com modpacks.

Só a pasta é obrigatória. As respostas ficam em `.minecraft-ia/config.json`, na sua pasta de usuário, e
valem para todas as sessões. Para mudar, peça: "mude o modpack do minecraft-ia" ou "agora quero focar
em magia".

São sugeridos os modpacks das pastas padrão de SKLauncher, CurseForge, Prism, Modrinth, ATLauncher,
GDLauncher, FTB App e do launcher oficial. De outros launchers, basta informar a pasta.

## Limitações

- Os dados são do último salvamento, não do instante exato.
- Sem a exportação, receitas e tags são as originais dos mods, sem as mudanças do modpack.
- Algumas receitas especiais, como as de abelhas e encantamentos, não têm item de entrada ou saída
  identificável e não aparecem na busca.
- Itens em redes AE2 e Refined Storage ainda não aparecem.
- O jogo não registra o dono de um baú. A base é deduzida pela sua cama e pelo tempo que você passou
  em cada lugar; casos duvidosos aparecem como "talvez do jogador".

## Solução de problemas

Veja o que o projeto lê do seu mundo:

```powershell
.venv\Scripts\python.exe -m minecraft_ia diagnostico
```

Para desconectar do Claude, feche o aplicativo e rode:

```powershell
.venv\Scripts\python.exe -m minecraft_ia desinstalar
```

## Desenvolvimento

```powershell
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest
```

Os testes criam um mundo falso e não usam o seu save.

```text
src/minecraft_ia/
  nbt.py         formato binário dos saves
  snbt.py        formato de texto das missões
  configuracao.py respostas da primeira configuração
  mundos.py      procura os mundos nos launchers
  jogador.py     posição, tempo, itens carregados e conquistas
  itens.py       extração de itens de qualquer bloco
  mapa.py        baús e máquinas do mapa
  missoes.py     FTB Quests
  receitas.py    interpretação de receitas de qualquer mod
  guias.py       textos dos guias dos mods
  catalogo.py    base local de receitas, tags e guias
  consultas.py   monta as respostas
  servidor.py    ferramentas oferecidas ao Claude
  instalador.py  conexão com o aplicativo
  cli.py         linha de comando
tests/           testes automatizados
```

## Licença

[MIT](LICENSE)

Projeto independente, sem vínculo com Mojang, Microsoft, Anthropic ou os autores dos modpacks.
