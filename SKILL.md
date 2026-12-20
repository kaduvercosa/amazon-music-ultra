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

Divergências só de plataforma: login por cookie da própria conta (sem
fluxo público de autorização), catálogo por ASIN e stream HD/Ultra HD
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
- Repositório `kaduvercosa/amazon-music-ultra` criado por Eduardo e
  conteúdo na branch `master`; PR #1 (`master` -> `main`) aberto por ele.
  Workflows ainda não estão no repositório (ferramenta sem permissão de
  Workflows, 403): Eduardo cola os 4 arquivos de `.github/workflows/` e
  troca a branch padrão para `master`; pending publisher do PyPI também
  é manual dele, como nos irmãos. Sem os workflows, o CI do PR não roda
  testes/qualidade — só o check do dependabot.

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
