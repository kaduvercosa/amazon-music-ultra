# Comandos — amazon-music-ultra

Mesma superfície dos irmãos (qobuz-dl-ultra/tidal-dl-ultra). Sem
argumentos: home em painéis com sessão, início rápido e todos os
comandos. `amdl <comando> --help` mostra opções e exemplo de cada um.

## Globais (antes do comando)

| Flag | Efeito |
|---|---|
| `--version` | versão do programa |
| `-r`, `--reset` | assistente de primeira configuração |
| `--perfil NOME` / `--profile NOME` | perfil de configuração separado |
| `-v`, `--verbose` / `--quiet` | mais/menos saída |
| `--no-color` | sem cor (equivale a `NO_COLOR`) |
| `-sc`, `--show-config` | mostrar a configuração |
| `--sync-db [PASTA]` | sincronizar o índice local |
| `--find-duplicates [PASTA]` | duplicatas por conteúdo |
| `--watch [PASTA]` | acompanhar novidades |

Códigos de saída: `0` ok, `1` falha, `2` uso incorreto, `130`
Ctrl+C/EOF, `10` em `update --check` quando há versão nova.

## Conta

### `login [--oauth|--cookie|--arquivo cookies.txt] [--regiao com.br] [--status]`

Login principal OAuth de aparelho, guiado: região da conta, URL de
login para abrir no navegador, colagem oculta da URL final
(maplanding), troca do código por tokens com registro do aparelho e
renovação sozinha; gravação restrita (0600) neste aparelho. Com login
já guardado, mostra o estado e pergunta manter/trocar. Alternativas:
`--cookie` cola o cookie do navegador (F12 → Rede → `cookie:`) e
`--arquivo` importa um `cookies.txt` (Netscape), só domínios
`amazon.*`, recusando vencido. Detalhes: [LOGIN.md](LOGIN.md).

### `auth` (aliases `user`, `account`, `me`, `info`) `[--json]`

Estado do login guardado (método, conta, região), sem nunca expor segredo. Sai `1`
se não houver sessão.

### `logout [-y]`

Apaga a sessão guardada neste aparelho (pede confirmação no terminal).

## Baixar e buscar

### `dl <url|asin> [...] [@lista.txt] [flags]`

Baixa faixa, álbum, playlist ou artista (artista: álbuns achados na
busca pelo nome). Aceita vários alvos e `@arquivo` com um alvo por
linha. Cabeçalho em painel com ASIN, qualidade pedida, destino (pasta
base) e modo paralelo; resumo final com a qualidade real entregue por
faixa e pasta com a etiqueta real (`[FLAC 24／96]`). Exige login OAuth
e o CDM Widevine configurado (`docs/WIDEVINE.md`); sem login ou sem
CDM, erro claro nomeando o que falta. `--dry-run` com login consulta
catálogo/manifesto e mostra o plano sem baixar nem gravar.

Flags comuns de download (também em `search`, `lucky`, `sync-*`,
`fila baixar`): `-d/--directory`, `-q/--quality {0,1,2}` (SD/HD/Ultra
HD), `--dry-run`, `--multi-tags/--no-multi-tags`,
`--max-workers/--concurrency`, `--segment-workers`, `--download-parts`,
`--adaptive-workers`, `--no-pipeline`, `--check-storage/
--no-check-storage`, `--no-fallback`, `--albums-only`, `--no-m3u`,
`--no-db`, `--playlist-as-albums`, `-ff/--folder-format`,
`-tf/--track-format`, `--no-lyrics`, `--no-lrc-files`,
`--og-cover/--no-og-cover`, `--no-cover`, `--limit-rate`, `--delay`,
`--proxy`, `--events`, `--on-complete`, `--on-error`, `--on-finish`.
Só no `dl`: `--tag-only`, `--no-sentinel`.

### `search <termo> [-t track|album|artist|playlist] [-n N]`

Busca no catálogo assinado e lista ASIN + título/artista em painel
(aliases `i`, `interactive`, `fun`).

### `lucky <termo> [-t tipo] [-n N]`

Baixa o primeiro resultado da busca.

### `sync-playlist <url> [-y] [--every MIN]` · `sync-favorites`

`sync-playlist` baixa a playlist pulando o que já existe (aliases
`sp`/`sf`). `sync-favorites`/`watch` não têm endpoint verificado na
referência e degradam com erro claro, sem inventar.

### `import-playlist <arquivo> [-n nome] [--auto] [--dry-run]`

Importa lista TXT/CSV/JSON: itens com ASIN/URL baixam direto; com
`--auto`, item em texto casa pelo primeiro resultado da busca de
faixas. `--dry-run` confere os itens sem baixar.

### `export-playlist <url|pasta> -o arquivo [--force]`

Exporta manifesto Ultra Playlist (JSON com ASIN/título/artista/álbum
por faixa), de pasta local ou da playlist da conta.

### `artists` · `watch` · `retry [pasta]`

Artistas da biblioteca; `retry` lê os `.missing.txt` e, com login,
retoma os ASINs pendentes pelo download normal. `watch` degrada
claro (sem endpoint verificado).

### `fila adicionar <url> [...]` · `listar` · `repetir` · `limpar [--falhados]` · `baixar`

Fila persistente de links no perfil atual.

## Biblioteca local (executa de verdade, sem conta)

Todos aceitam `[pasta]` (padrão: `directory` do config), `--dry-run`
onde faz sentido e `--json` para saída de máquina.

- `tags` — retag retroativo: `--offline`, `--multi-tags/
  --no-multi-tags`, `--suggest-names`, `--report [arquivo]`,
  `--continuous-track-numbers`, `--tags-only/--covers-only/--both`,
  `--force-covers`, `--limit`, `--max-workers`. Nunca apaga valor
  existente com vazio.
- `lyrics` — letras retroativas: grava `.lrc` da letra embutida e,
  com login, busca na conta pelo `AMAZON_ASIN` da tag o que faltar;
  `--force`, `--provedor`, `--refazer-pausas`, `--limit`.
- `duplicates` (`dups`) — duplicatas por conteúdo; `--por-isrc`, `--json`.
- `cleanup` (`clean`) — simula por padrão; `--apagar` remove sobras de
  download e pastas vazias; `--idade HORAS` só as mais velhas.
- `organize` (`rename`) — move para `Artista/Álbum/NN. Título` pelas
  tags, levando o `.lrc`; simulação prevê colisões.
- `library` (`lib`) / `stats [--artistas]` / `scan` — biblioteca,
  estatísticas e varredura, com `--json`.
- `inspect <arquivo|pasta>` — qualidade real, formato e tags por
  arquivo; `--resumo`, `--completo`, `--json`. Arquivo corrompido não
  derruba a pasta.
- `sync-db` — índice local em `catalogo-local.json` no perfil.

## Programa

- `config [show|path|get|set|reset|completar|perfis|preferencias]`
  (alias `cfg`) — mesma tabela de chaves dos irmãos; `set` valida e
  preserva comentários; credencial é recusada aqui (use `amdl login`).
- `doctor` (`check`) `[--json] [--fix]` — diagnóstico em painel:
  versão, Python, ultra-core, login, região, Widevine, pasta,
  qualidade; `--fix` cria a pasta e completa o config.
- `perfil [nome]` / `perfis` — perfis separados (config, login, fila).
- `completion bash|zsh|fish` — script de completar comandos.
- `update [--check] [--json]` — verifica versão nova no PyPI.
- `atalho` — dica do iOS/a-Shell.

## Estado de validação

Local: completo e testado offline. Catálogo/busca/manifesto/
descriptografia: dependem de endpoint interno verificado na conta real
e degradam com erro claro até lá — nenhum endpoint é inventado.
