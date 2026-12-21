# Changelog

## Não lançado

- Autocorreção de caminho de container iOS antigo, igual aos irmãos:
  `directory` gravado com o UUID de um container antigo e o mesmo
  sufixo `Documents/...` é regravado uma vez como `~/Documents/...`
  no `config.ini`, e o aviso de destino indisponível some nas
  próximas execuções. Destino externo (iCloud/Arquivos) realmente
  indisponível é preservado como está, sem regravar. O amazon não tem
  `video_directory` (sem vídeo na plataforma). Confirmação no
  iPhone/a-Shell real continua pendente.
- Caminhos estáveis no Documents (iOS/a-Shell) e descoberta do
  `.wvd`: novo `configuracao/paths.py` no desenho do `paths.py` do
  qobuz — config e credenciais em `Documents/.amazon-music-ultra`,
  um `.wvd` existente colocado pelo usuário em `Documents` ou
  subpasta combinada é descoberto, o caminho é registrado em
  `widevine_cdm` e os downloads puxam dele direto (configurado
  existente vence; configurado sumido cai para a descoberta).
  `doctor` mostra config, credenciais e origem/caminho do CDM sem
  expor segredo. O programa não cria nem extrai credencial
  Widevine: um `.wvd` válido não nasce do login da Amazon.
  Confirmação no iPhone/a-Shell real continua pendente.
- Download implementado igual ao amzdl (pedido após o login funcionar
  no aparelho real e o `dl` parar na validação pendente): metadados
  pela API mobile assinada com ADP (RSA PKCS#1 v1.5/SHA-256 em Python
  puro, chave do aparelho do login OAuth), `authorizeDevice` preguiçoso
  gravando `customer_id` (sessões antigas ganham o campo na primeira
  vez), manifesto DASH com tier/bitDepth/PSSH web e seleção pela
  qualidade real (fallback respeitado, espacial fora da seleção
  linear), chave Widevine com o `.wvd` do próprio usuário como extra
  opcional (nenhum CDM embutido; `docs/WIDEVINE.md`), descriptografia
  CENC/AES-CTR em Python puro (AES próprio como reserva, cryptography
  como caminho rápido), remux FLAC/Opus/MP4/AC-4 sem ffmpeg,
  tags/capa/.lrc sem apagar valor com vazio, pasta com a etiqueta da
  qualidade real (`[FLAC 24／96]`, mista agrupada), pool com
  backpressure, resumo no visual dos irmãos, sentinela `.missing.txt`
  para o retry, e `search`/`lucky`/`sync-playlist`/`export-playlist`/
  `import-playlist --auto`/retry/letra retroativa pela conta de
  verdade. Login só por cookie degrada claro (não assina). SD é Opus,
  não AAC. Validação do download na conta real com o `.wvd` do dono
  continua pendente; `sync-favorites`/`watch` seguem sem endpoint
  verificado, degradando claro.

- Colagem da URL aceita no a-Shell real: prompt e pontinhos vão para
  o stderr, nunca para o descritor de leitura. No a-Shell o stdin é
  pipe somente leitura (isatty virtual, termios simulado ligando o
  modo interativo sem eco) e escrever o prompt nele descartava o
  candidato antes de ler qualquer byte — a colagem não era aceita
  em nenhum teclado. Sem nenhum caminho oculto, a leitura degrada
  para visível avisando na tela antes, em vez de recusar o login.
  Confirmação no iPhone/a-Shell real continua pendente.
- Login no a-Shell sem `[Errno 9] Bad file descriptor`: a leitura
  oculta tenta o stdin (onde a pessoa digita) antes do `/dev/tty`,
  que no aparelho real abria mas recusava `termios`; descritor que
  recusa o modo cru passa para o próximo candidato e, sem nenhum,
  o erro nomeia a alternativa em vez de mostrar o Errno cru.
  Confirmação no iPhone/a-Shell real continua pendente.
- `accent_color` nomeado/inválido nunca bloqueia comando (ponte
  local igual à dos irmãos até o ultra-core publicar a correção):
  `red`/`vermelho`/`azul` são aceitos e aplicados, inválido cai na
  cor padrão com aviso uma vez no stderr e o doctor aponta;
  `config set accent_color red` grava o `R;G;B` canônico.
- Colagem da URL final do OAuth corrigida no a-Shell: a leitura oculta
  saiu do modo canônico do getpass (que quebrava/travava a colagem
  longa no aparelho) para modo cru do terminal, aceitando a URL em
  rajadas, com quebra no meio e colagem sinalizada, sem ecoar o
  segredo (só pontinhos de progresso); a extração limpa espaços/
  quebras e pega só o código de autorização da URL.
- Login OAuth de aparelho como principal, igual aos projetos de
  referência: `amdl login` mostra a URL, o usuário entra no navegador,
  cola a URL final (maplanding) com colagem oculta, o programa troca
  o código por tokens registrando o aparelho e renova sozinho; cookie
  vira alternativa (`--cookie`/`--arquivo`), oferecida na hora se o
  OAuth for recusado. Fluxo ainda não verificado na conta real.

- Login guiado de verdade: `amdl login` mostra passo a passo onde pegar
  o cookie (computador e iPhone/iPad), aceita colagem oculta ou
  `--arquivo cookies.txt`, valida formato/cookie de sessão/vencimento
  com erro claro e guarda 0600; `amdl auth` mostra o estado sem expor
  segredo. Documentação completa em `docs/LOGIN.md`, README e
  `docs/COMANDOS.md` reescritos, `docs/config.example.ini` novo.
- Paridade com os irmãos: home/doctor/assistente nas 6 etapas em
  painéis do ultra-core (accent só em comando/rótulo), config na tabela
  comum do núcleo + extras Amazon, aliases, flags comuns de download,
  fila local, import/export-playlist, update, `config
  path/completar/preferencias`, modos locais com `--json`, erro de uso
  em pt-BR (saída 2), licença SPDX e Ruff ampliado.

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
