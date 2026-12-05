# Validação no RG DS Plus

Teste privado em 05/12/2026 no RG DS Plus com BananaOS 0.6.0.1. A sessão de
teste usou seu próprio `conf/` e o painel inferior DSI-1 a 1024×768. O renderer
reportou `Mali-G52 r1 (Panfrost), OpenGL ES 3.1 Mesa 25.0.7`. O ELF AArch64
do teste tem SHA-256
`b0a227493049e480a92c593108d3c561cdd10bb35b4e74a4eae371088f5c13b3`.

## Menu, controles e imagem

- Abertura física de F2 + Start registrada. O menu especial do ex-alo e o
  Puppycam não estão presentes na tabela de símbolos desse ELF. Eventos de
  Start sozinho chegaram ao jogo como `0x1000`. A sessão encerrou com status 0.
- O log de entradas físicas confirmou `BTN_Z` (309) no dispositivo F2,
  `BTN_START` (315), A (305) e esquerda (546) no controle integrado. Foram
  observadas amostras de analógico com máscara de câmera zero, além dos
  C-buttons esquerdo (`0x0002`) e inferior (`0x0004`). Isso não substitui um
  rastreio completo de cada seta em repouso e em movimento, nem a confirmação
  física individual de L2 e R1.
- A mudança para 320×240 redimensionou o framebuffer interno. 640×480 também
  inicializou. A preferência de resolução e a do overlay foram carregadas na
  abertura seguinte; restam ensaios nas duas outras resoluções. A captura
  final confirma o overlay no painel superior e o rosto centrado como
  marcador único, com a música no canto inferior direito.
- O caminho de dithering RGBA16 executou com a opção ligada no Panfrost; a
  comparação visual ligada/desligada no mesmo quadro ainda não foi feita.
- A configuração foi escrita no `conf/` experimental, separado da
  instalação existente. O jogo criou o arquivo de save experimental.
  O menu usa a pausa do dispositivo SDL de áudio enquanto suspende o loop;
  ainda falta registrar uma verificação audível completa e a gravação
  normal do progresso com uma estrela.

## Comparação de desempenho

Mesmo ELF, resolução interna 320×240, overlay superior ativo e tela inicial,
sem jogar. Faixas de três janelas de aproximadamente cinco segundos por modo:

| Painel inferior | Atualizações de jogo/s | Swaps superiores/s | Escritas inferiores/s |
| --- | ---: | ---: | ---: |
| Ativo | 29,74–30,00 | 59,48–60,00 | 0,20–0,60 |
| Desativado | 29,91–30,01 | 59,82–60,02 | 0 |

O jogo simula a cerca de 30 Hz e envia um quadro intermediário para cada
quadro lógico. Isso explica a taxa de swaps próxima de 60 Hz; swaps não são
atualizações de jogo nem uma medição independente da taxa física do painel.
A tela inicial não é um teste representativo das fases mais pesadas.

## Preparação e auditoria

- Preparação em diretório vazio: ROM ausente e ROM incorreta (inclusive
  arquivo de 8 MiB com hash incorreto) falharam sem criar assets. A ROM US
  correta gerou os três arquivos, uma segunda execução os reutilizou, e a
  verificação com um save sentinela confirmou que o preparador não o tocou.
- Os campos e arrays das 209 animações e os 7 demos reconstruídos foram
  comparados com o link privado anterior. Todos coincidiram. No RG DS Plus,
  o executável abriu as tabelas externas e passou pela introdução e pelo
  mapa. Nenhum compilador é chamado pelo launcher.
- O auditor encontrou as 26 amostras de HUD no ELF convencional. Também
  encontrou **9.972 bytes** de colisão do Bob-omb Battlefield derivados do
  MIO0 da ROM, inclusive no link `EXTERNAL_DATA=1`. Esse link muda onde
  texturas e áudio ficam, mas não basta para liberar o ELF. O `base.zip`
  desse build privado contém dados extraídos. Nenhum ZIP de instalação
  distribuível foi gerado ou publicado.
- As capturas e os binários privados ficaram fora do Git. O mapa usado
  no teste veio de um pack local. A permissão de redistribuição dos mapas
  do Ultimate para este fork não foi confirmada.

## Separação da colisão pelo método do OoT

O link ARM64 `EXTERNAL_DATA=1` posterior tem SHA-256
`93edffbadf3806d89f2b89b4a473e6401d0ba986e3811f8dbb3f7e75cc893ab8`.
As 47 tabelas de colisão das áreas (396.204 bytes) passaram para
`.banana_collision`, uma reserva NOBITS gravável, alinhada em páginas,
sem sobreposição com bytes de arquivo ou GNU RELRO. O link mantém os
símbolos que os scripts de fase já usam. O preparador usa offsets MIO0
e CRCs do layout ARM64; a ROM continua validada por SHA-256.

- Cada uma das 47 tabelas reconstruídas coincide byte por byte com o
  ELF privado anterior. As 47 sequências completas estavam no arquivo
  antigo e não aparecem no ELF novo. Isso cobre as tabelas de terreno
  listadas, não colisão dinâmica de objetos.
- Uma fixture AArch64 em QEMU executou o carregador real: restaurou as
  47 tabelas, rejeitou arquivo ausente e byte alterado e comprovou que
  a região ficou somente leitura após a restauração.
- O ELF completo preparou e restaurou as 47 tabelas no RG DS Plus,
  usando um diretório temporário vazio, Panfrost offscreen e `base.zip`
  privado. O log chegou ao loop de jogo. Não houve verificação visual
  nem teste de colisão jogando nessa execução.
- O auditor ainda confirma **384 bytes de vértices renderizados** de
  Bob-omb Battlefield no ELF, convertidos das posições s16 da ROM para
  floats do port. O `res/base.zip` desse build continua privado e ainda
  não há um ZIP que o jogador possa instalar antes de fornecer a ROM.
