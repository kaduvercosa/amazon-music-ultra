# SKILL.md — amazon-music-ultra

Memória oficial do projeto. Atualizar as seções afetadas e o registro de
alterações a cada mudança; README só quando visível ao usuário final.
Código, comentários, mensagens, testes e commits em pt-BR.

## 1. O que é

Terceiro irmão da família ultra (qobuz-dl-ultra, tidal-dl-ultra), sobre o
ultra-core >=0.9.1,<0.10. Mesma organização por domínios
(api/cli/configuracao/downloads/biblioteca/letras/tags/ui/nucleo),
mesmos comandos/modos, config, assistente, terminal (accent só em
comando/rótulo antes de ':'), pool com backpressure, qualidade real em
tudo e regra de nunca apagar valor existente com vazio.

Divergências só de plataforma: login OAuth de aparelho pelo navegador
(fluxo interno do app mobile, sem fluxo público para terceiros;
cookie como alternativa), catálogo por ASIN e stream HD/Ultra HD
protegido por Widevine (extra opcional `[widevine]`, núcleo Python puro
para o a-Shell).

## 2. Estado e pendências de validação

- Validado offline: CLI/home/config/doctor, ASIN, settings com
  normalização iOS, pool (ordem/falha isolada/dry-run), tags, manifesto
  DASH genérico, degradação Widevine/login.
- NÃO verificado (não inventar): endpoints internos de
  catálogo/busca/manifesto/sessão, campos reais, codec/taxa do stream,
  descriptografia Widevine e suporte no iPhone/a-Shell. Cada caminho
  degrada com `NaoVerificadoError`/`WidevineIndisponivelError` claro.
- Repositório `kaduvercosa/amazon-music-ultra` na branch `master`
  (padrão), workflows colados por Eduardo e rodando. Pending publisher
  do PyPI continua manual dele, como nos irmãos; nada publicado ainda.
- Login guiado (2026-12-20): principal é OAuth de aparelho igual aos
  projetos de referência (`amazon_dl/api/oauth.py`: PKCE S256, URL
  /ap/signin, colagem oculta da URL final maplanding, registro em
  /auth/register, renovação em /auth/token; tokens+cookies do site
  guardados 0600). Cookie é alternativa (`--cookie`/`--arquivo`),
  oferecida se o OAuth recusar. NÃO verificado na conta real ainda —
  dito na tela, nunca fingido. `docs/LOGIN.md` é a referência.
  Colagem oculta é leitura em modo cru do terminal
  (`cli/login.py:_ler_oculto_tty`), não getpass: no a-Shell o modo
  canônico quebrava a colagem da URL longa no aparelho real.
  Candidatos em ordem: stdin, depois `/dev/tty` -- no aparelho o
  `/dev/tty` abriu mas `tcgetattr` deu `[Errno 9] Bad file
  descriptor` após confirmar a região; descritor que recusa
  termios passa ao próximo e nenhum Errno cru chega à tela.
  Diagnóstico no fonte do a-Shell (2026-12-20): sem PTY, stdin é
  pipe somente leitura com isatty virtual, termios simulado
  (tcgetattr liga modo interativo sem eco, tcsetattr no-op) e a
  colagem chega numa rajada só nos dois teclados; o leitor escrevia
  prompt/pontinhos no fd de leitura, falhava e descartava o stdin
  antes de qualquer byte -- "não aceita colar". Prompt/pontinhos
  agora vão ao stderr (`_mostrar`), nunca ao fd de leitura; sem
  caminho oculto, degrada para leitura visível avisando na tela
  (`_ler_visivel`) em vez de recusar. Regressão simulando o
  a-Shell em `tests/unit/test_colagem_url.py`. Confirmação no
  a-Shell real: pendente.
- `accent_color` nomeado/inválido: ponte local
  (`configuracao/accent.py`, igual à do tidal) até o ultra-core
  publicar a correção de raiz -- nome básico EN/pt-BR aplicado,
  inválido na cor padrão com aviso uma vez (stderr) e doctor
  apontando, `config set` gravando `R;G;B` canônico. Sem a ponte,
  `red` bloqueava qualquer comando, inclusive o `config set` que
  corrigiria. Quando o núcleo publicar, a tabela local sai.
- Paridade de superfície: home/doctor/assistente em painéis do
  ultra-core, config na tabela comum do núcleo + extras, aliases,
  fila local, import/export-playlist, update, config
  path/completar/preferencias, modos locais com --json.

## 3. Regras vigentes

- Merge só com tudo correto, tudo mesmo (CI verde, review/devin-ai
  resolvido ou provado sem defeito, nada pendente conhecido).
- Release: notas sempre do changelog automático do GitHub.
- Visual/fluxo novo: mostrar antes de aprovar, por programa.
- Qualidade real do conteúdo em tudo; tier nunca promete taxa.

## 4. CI

Workflows em `.github/workflows/` (tests com JUnit XML e cobertura,
qualidade Ruff/mypy/Vulture bloqueantes, pypi com tag x versão,
changelog automático, dependabot sem auto-merge). Gravação de workflow
é manual do dono se a ferramenta não tiver permissão.

## Registro de alterações

- 2026-12-20: criação do projeto (esqueleto completo offline).
- 2026-12-20: correções dos 9 apontamentos do devin-ai no PR #1 (perfil,
  assistente acessível, comandos locais reais, `%` em config, código de
  saída do módulo, completion executável, link quebrado, cookie 0600 e
  login oculto) e segunda rodada com 7 apontamentos do código de correção,
  com regressões em `tests/unit/test_review_pr1.py`.
- 2026-12-20: paridade/login guiado/docs (queixa: básico demais, sem login nem documentação).
- 2026-12-20: login OAuth de aparelho como principal (queixa: cookie manual sem saber como pegar; referência amzdl).
- 2026-12-20: colagem da URL final em modo cru (queixa: colar no terminal do a-Shell sempre bugava; preferência dele: URL mesmo, programa pega o código).
- 2026-12-20: login sem Errno 9 no a-Shell (stdin antes do /dev/tty, fallback entre candidatos) + ponte local do accent_color igual aos irmãos (queixas no aparelho real: `[Errno 9] Bad file descriptor` após a região; `accent_color = red` bloqueando login e config set).
- 2026-12-20: colagem aceita no a-Shell (prompt/pontinhos no stderr, nunca no fd de leitura; degradação visível avisada sem caminho oculto) -- queixa no aparelho real: colar a URL não era aceito em nenhum teclado.
