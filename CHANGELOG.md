# Changelog

## Não lançado

- Correções do review do PR #1 (devin-ai, 9 apontamentos): `config set`
  respeita `--perfil`; assistente acessível por `config reset`/`-r` e na
  primeira execução interativa; comandos locais executam de verdade
  (inspect/artists/tags/cleanup/organize/lyrics embutido/sync-db/retry/
  perfil/perfis) ou degradam com erro, sem sucesso simulado; config aceita
  `%` em caminho; `python -m amazon_dl` propaga o código de saída;
  `completion bash|zsh|fish` emite script executável; link de áudio
  quebrado não derruba a biblioteca; cookie nasce `0600` e o login pede
  com digitação oculta, sem opção na linha de comando.

- Criação do amazon-music-ultra: pacote, CLI com os mesmos comandos/modos
  dos irmãos, config, assistente de primeira configuração, terminal no
  desenho único, pool com backpressure do ultra-core, tags/letras/
  biblioteca locais, adaptador Amazon (ASIN, login por cookie, manifesto
  DASH genérico) e Widevine como extra opcional com degradação elegante.
- Segunda rodada do review do PR #1 (7 apontamentos): cleanup só remove
  sobra de download de áudio; cookie gravado atomicamente sem exigir
  `os.fchmod` (Windows); letras embutidas MP3 (USLT) e M4A (©lyr);
  organize leva o `.lrc`, prevê colisões na simulação e recria link
  relativo válido; inspect de arquivo corrompido não derruba a pasta.
- Pendente de validação na conta real/aparelho: endpoints internos de
  catálogo/busca/manifesto, validação de sessão e descriptografia no
  iPhone/a-Shell. Nada disso é inventado: degrada com erro claro.
