# minecraft-ia

Conecta o Claude ao seu mundo de Minecraft. Você pergunta "o que faço agora?" e a IA responde
depois de olhar seus itens, seus baús, sua posição, os dias de jogo e suas missões.

O foco atual é o **All the Mods 10** (Minecraft 1.21.1, NeoForge) em mundo single player.
Outros modpacks com FTB Quests podem funcionar, mas ainda não são garantidos.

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
| `listar_mundos` e `selecionar_mundo` | Mundos encontrados e troca do mundo consultado |

## Instalação

Requisitos: Windows, [Claude para computador](https://claude.ai/download),
[uv](https://docs.astral.sh/uv/) e Python 3.12 ou mais recente.

1. Feche o Claude por completo, também no ícone perto do relógio.
2. Abra a pasta do projeto e dê dois cliques em `instalar.bat`.
3. Abra o Claude.

A instalação é feita uma vez só. Ela guarda uma cópia da configuração anterior do Claude antes de
adicionar o servidor. Não mova a pasta do projeto depois; se mover, rode `instalar.bat` de novo.

## Uso

1. Jogue normalmente.
2. Antes de perguntar, aperte **Esc** no jogo: em single player, pausar salva o mundo.
3. Em uma conversa do Claude, pergunte:
   - "O que faço agora no Minecraft?"
   - "Tenho itens para começar o Create?"
   - "Onde guardei meu ferro?"
   - "Quais missões consigo entregar com o que já tenho?"

## Configuração

Tudo é opcional. Copie `.env.example` para `.env`, edite e reinicie o Claude.

| Variável | Para que serve |
|---|---|
| `MINECRAFT_IA_MUNDO` | Mundo padrão. Vazio usa o mundo salvo por último |
| `MINECRAFT_IA_PASTAS` | Pastas extras de instâncias, separadas por `;` |

São reconhecidas as pastas padrão de SKLauncher, CurseForge, Prism, Modrinth, ATLauncher,
GDLauncher, FTB App e do launcher oficial.

## Limitações

- Os dados são do último salvamento, não do instante exato.
- Receitas ainda não são consultadas. O que a IA disser de memória deve ser conferido no JEI.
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
  mundos.py      procura os mundos nos launchers
  jogador.py     posição, tempo, itens carregados e conquistas
  itens.py       extração de itens de qualquer bloco
  mapa.py        baús e máquinas do mapa
  missoes.py     FTB Quests
  consultas.py   monta as respostas
  servidor.py    ferramentas oferecidas ao Claude
  instalador.py  conexão com o aplicativo
  cli.py         linha de comando
tests/           testes automatizados
```

## Licença

[MIT](LICENSE)
