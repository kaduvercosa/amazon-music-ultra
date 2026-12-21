# amazon-music-ultra

Downloader de terminal para o Amazon Music (HD/Ultra HD), irmão do
[qobuz-dl-ultra](https://github.com/kaduvercosa/qobuz-dl-ultra) e do
[tidal-dl-ultra](https://github.com/kaduvercosa/tidal-dl-ultra), sobre o
[ultra-core](https://github.com/kaduvercosa/ultra-core): mesma organização
por domínios, mesmos comandos/modos, mesmo assistente, mesmo terminal
(painéis com `accent_color`, árvore de downloads paralelos, resumo
explicado) e mesma complexidade. Só diverge o que a plataforma impõe:
login OAuth de aparelho pelo navegador, catálogo por ASIN e stream
protegido por Widevine.

> **Estado honesto:** login OAuth confirmado no aparelho real e
> download implementado igual aos projetos de referência (amzdl):
> metadados e manifesto DASH pela API mobile assinada, chave Widevine
> com o `.wvd` do próprio usuário, descriptografia CENC e remux em
> Python puro, tags/capa/.lrc e qualidade real por faixa. A validação
> do download contra a conta real (com o `.wvd` do dono) é a etapa que
> falta; nada de endpoint, campo ou qualidade inventado. Ver
> `docs/WIDEVINE.md` e `SKILL.md`.

## Instalação

```bash
pip install amazon-music-ultra
# descriptografia Widevine (extra opcional):
pip install 'amazon-music-ultra[widevine]'
```

Para testar a versão em desenvolvimento no a-Shell (iPhone/iPad):

```bash
git clone https://github.com/kaduvercosa/amazon-music-ultra.git
cd amazon-music-ultra
pip install -e .
amdl
```

Núcleo 100% Python puro: instala no a-Shell sem compilar nada. Sem o
extra Widevine o programa abre, configura, faz login, busca e
diagnostica; só o download protegido falha, com erro nomeando o que
falta. Para baixar, coloque o seu CDM (`.wvd`) na pasta Documents
do a-Shell: a descoberta é automática e o caminho fica registrado
(config e credenciais moram em `Documents/.amazon-music-ultra`).
Também dá para apontar com
`amdl config set widevine_cdm <arquivo.wvd>` (o que é e segurança:
[docs/WIDEVINE.md](docs/WIDEVINE.md)).

## Início rápido

```bash
amdl login        # entrar pelo navegador (OAuth, passo a passo guiado)
amdl dl https://music.amazon.com.br/albums/B077FLX9ZQ
amdl doctor       # diagnóstico (login, Widevine, ultra-core, pasta)
```

Na primeira execução interativa, o assistente de configuração abre
sozinho: cor de destaque, login (pulável), pasta, qualidade, nomes com
exemplo, preferências e resumo. Para refazer: `amdl config reset`.

## Login

`amdl login` é OAuth de aparelho, igual aos projetos de referência: o
programa mostra a URL de login, você entra no navegador (senha e 2FA
só lá, nunca no programa), cai numa página em branco e cola a URL
completa dela. O programa troca o código por tokens, registra o
aparelho e renova sozinho. No iPhone/iPad funciona no Safari mesmo,
sem computador. Alternativas documentadas: `amdl login --cookie`
(colar o cookie do navegador) e `amdl login --arquivo cookies.txt`.

Passo a passo completo, com erros comuns e segurança:
[docs/LOGIN.md](docs/LOGIN.md). Conferir/trocar/sair: `amdl auth`,
`amdl login`, `amdl logout`.

## Uso

```bash
amdl                                   # home com todos os comandos e a sessão
amdl search "the weeknd" -t album      # buscar no catálogo
amdl dl <url|asin> [<url> ...]         # baixar (vários alvos, @lista.txt)
amdl dl <url> --dry-run                # simula sem baixar nem gravar
amdl dl <url> -q 2 --multi-tags        # Ultra HD, tags com vários valores
amdl sync-playlist <url>               # sincronizar playlist
amdl import-playlist lista.txt --dry-run
amdl fila adicionar <url> && amdl fila baixar
amdl tags ~/Musicas --offline          # retag retroativo local
amdl lyrics ~/Musicas                  # letras retroativas
amdl duplicates ~/Musicas              # duplicatas por conteúdo
amdl cleanup ~/Musicas                 # simula; --apagar remove
amdl organize ~/Musicas --dry-run
amdl inspect ~/Musicas --json
amdl config show
amdl config set directory "$PWD/Amazon Music Downloads"
amdl config set region com.br
amdl --perfil casa doctor              # perfil de configuração separado
```

Referência completa de comandos, flags e códigos de saída:
[docs/COMANDOS.md](docs/COMANDOS.md). Exemplo comentado de config:
[docs/config.example.ini](docs/config.example.ini).

## Qualidade

Qualidade pedida por tier (0=SD, 1=HD, 2=Ultra HD); a qualidade mostrada
em terminal, tags, resumo e nome da pasta é sempre a **real do conteúdo,
por faixa**, nunca o teto do tier. Álbum/playlist com qualidades mistas
mostra as qualidades distintas agrupadas.

## Configuração

Mesma tabela de chaves dos irmãos (via ultra-core): `directory`,
`quality`, `accent_color`, `folder_format`, `track_format`,
`max_workers`, letras/capas/hooks etc., mais os extras da plataforma
(`region`, `widevine_cdm`). Credencial nunca mora no `config.ini`.
`accent_color` aceita nome básico de cor (`red`, `vermelho`, `azul`)
ou `R;G;B`; valor inválido cai na cor padrão com aviso e nunca
bloqueia comando nenhum. No iOS/a-Shell, se o `directory` gravado
apontar para um container antigo do app (o UUID muda a cada
reinstalação) com o mesmo sufixo `Documents/...`, ele é regravado uma
vez como `~/Documents/...` e o aviso de destino indisponível some;
destino externo (iCloud/Arquivos) realmente indisponível é preservado
como está, sem regravar.

```bash
amdl config show          # tudo, em painel
amdl config path          # onde fica o config.ini
amdl config completar     # acrescenta chaves que faltam, sem mudar nada
amdl config preferencias  # assistente guiado
```

## Licença

GPL-3.0-or-later. Projeto não afiliado à Amazon; use com a sua conta e
respeite os termos do serviço e a legislação aplicável.
