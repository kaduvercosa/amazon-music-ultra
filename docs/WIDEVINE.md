# Widevine e o arquivo .wvd — amazon-music-ultra

O stream do Amazon Music é protegido por Widevine. Para baixar, o
programa precisa de duas coisas além do login:

1. O **extra opcional** `[widevine]` (o `pywidevine`, Python puro):

   ```bash
   pip install 'amazon-music-ultra[widevine]'
   ```

   No a-Shell, com o clone editável:

   ```bash
   pip install pywidevine
   ```

2. Um **CDM Widevine seu**, no formato `.wvd`. O caminho mais
   simples no iPhone/iPad: **coloque o arquivo na pasta Documents**
   do a-Shell (pelo app Arquivos, por exemplo) e rode:

   ```bash
   amdl doctor   # descobre o .wvd, registra o caminho e confere
   ```

   A descoberta procura, nesta ordem: pasta de config
   (`Documents/.amazon-music-ultra`), `Documents/amazon-music-ultra`,
   a raiz de `Documents`, as subpastas `widevine`/`cdm` e as demais
   subpastas imediatas de `Documents` (nunca a pasta de downloads).
   O caminho achado é gravado em `widevine_cdm` no `config.ini`
   (`Documents/.amazon-music-ultra/config.ini`, junto das
   credenciais em `credentials.json`), e os downloads seguintes
   puxam dele direto. Se o arquivo mudar de lugar, basta ele voltar
   para `Documents`: a descoberta corrige o caminho sozinha.

   Também dá para apontar manualmente, e o configurado existente
   sempre vence a descoberta:

   ```bash
   amdl config set widevine_cdm /caminho/para/seu-aparelho.wvd
   ```

## O que é o .wvd

É a credencial de um aparelho Widevine provisionado (o mesmo tipo de
arquivo que os outros downloader de Amazon Music usam): com ele, o
programa monta o desafio de licença a partir do PSSH do manifesto, a
Amazon devolve a licença da **sua** conta e dela sai a chave que
descriptografa a faixa. Sem o arquivo, o programa abre, faz login,
busca e diagnostica normalmente — só o download protegido falha, com
erro nomeando o que falta.

## Segurança (importante)

- O `.wvd` é **credencial**: trate como senha. Fica só no seu
  aparelho, no caminho que você configurar.
- **Nunca envie o arquivo em chat, e-mail ou repositório** — nem para
  mim, nem para ninguém. O programa nunca pede o conteúdo dele; só o
  caminho local.
- Este projeto **não embute nem baixa CDM de terceiro** e **não
  cria um `.wvd` a partir do login**: o arquivo é credencial de
  aparelho Widevine provisionado, não nasce da conta Amazon. Ele
  tem de ser seu, obtido do seu próprio aparelho/conta pelos meios
  que você já usa para os outros programas. Se você ainda não tem um,
  o download fica pendente dessa etapa — o resto do programa funciona.
- A descoberta em `Documents` só olha nome/tamanho/data dos
  arquivos `.wvd`; o conteúdo nunca é exibido nem sai do aparelho.

## Como o download usa

`amdl dl <url>` resolve os metadados e o manifesto DASH pela API
mobile assinada da sua sessão, escolhe a representação do nível
pedido (SD/HD/Ultra HD), baixa o stream, pede a licença com o seu
`.wvd`, descriptografa (CENC/AES-CTR em Python puro, sem ffmpeg) e
remonta FLAC/Opus/MP4 com tags, capa e letra. A qualidade mostrada é
sempre a real da faixa entregue.

Erros comuns:

- `extra [widevine] não instalado` → instale o extra acima.
- `CDM Widevine não achado` → coloque o `.wvd` em `Documents` e
  rode `amdl doctor`, ou use o `config set` acima.
- `CDM Widevine não encontrado: <caminho>` → o configurado sumiu;
  coloque o arquivo em `Documents` que a descoberta corrige, ou
  confira o caminho (no a-Shell, dentro da pasta do app).
- `não consegui ler o CDM` → o arquivo não é um `.wvd` válido.
