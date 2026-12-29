# FirstCheck (v0.14)

Nome novo desde 2026-12-28 (antes: Barros Industrial Diagnostics no Windows, Barros Viewer no Android); crédito "Created by Daniel Barros". Passa a 1.0 depois do teste com os técnicos.

Ferramenta Python/Tkinter, somente leitura, offline, para técnicos Scania.
Mostra alarmes e entradas/saídas a partir de backups PLC (Fanuc PMC, LADDER-III)
e desenhos elétricos. Não altera nenhum projeto de PLC.

## Regras do projeto
- Nunca escrever em projetos de produção nem em `G:`. Trabalhar só em cópias.
- A ferramenta é somente leitura. Nada deve gravar no PLC nem nos arquivos de origem.
- Tudo no programa em inglês: telas, mensagens, nomes de arquivos, código e comentários. Nada em português (decisão do Daniel, 2026-12-22). A conversa com o Daniel continua em português.
- Os testes devem continuar passando antes de qualquer entrega (209/209 em 2026-12-28).

## Decisões já tomadas (Daniel)
- Mostrar só bits diretamente ativados no ladder. Alarme sem bit direto: o técnico diagnostica do jeito normal.
- Nomes de entrada/saída vêm dos desenhos; melhorar a leitura quando o desenho tiver o nome.
- Aba separada "Inputs / Outputs (drawing)" com exportação CSV (já existe em v0.14).
- Texto com "?" no lugar de letras acentuadas deve ser reparado (v0.14 melhora o reparo para sv/de).

- Alarmes que o programa nunca pode ligar (always false ou bit não usado) não aparecem em nenhum filtro; a busca pelo número exato diz o motivo.
- O nome do alarme é o título do desenho do ladder.
- Máquinas GSA são os portais: mostrar "Portal 20/30/40/50/80", nunca "OP20.1". As MAG continuam com OP (ex.: SV39021 = OP20.1).
- Nomes confirmados das máquinas ficam em `machine_names.csv` e valem mais que o desenho. SV39041 = OP80.1; SV39025 = "Portal 2 OP20" (a única assim). No CH3, os oito transportes GROB também são portais (decisão de 2026-12-23): SV94502 = Portal 020, 09 = 030, 15 = 040, 20 = 040, 30 = 080, 35 = 094, 39 = 110, 46 = 125.

- Siemens (2026-12-23): escolha de setor na tela inicial. CH2 = as 19 Fanuc mais SV39033, SV39038, SV39040, SV39043 e SV39044 (`D:\Backups\CH2`). CH3 = SV945xx (`D:\Backups\CBE1` e `D:\Backups\CH3 Ventilation`; desenhos em `D:\Ritiningar`). Piloto: SV94516 (OP040A); as outras 40 GROB entraram em 2026-12-23 (41 no total). Usar sempre o backup mais novo. Só ler essas pastas; exportar na VM SIMATIC_Manager a partir de cópias.

## Estrutura
Pasta do código (relativa a esta raiz):
`Barros_Industrial_Diagnostics_v0_14_claude_code_1\Barros_Industrial_Diagnostics_v0_14_claude_code\`
As pastas `SV*` na raiz são as máquinas. Os arquivos abaixo ficam na pasta do código:

- `diagnostics.py`: fluxo principal e interface Tk.
- `symbolic_import.py`: importa exportação simbólica MAG (`%@2-D`, `%@3-D`).
- `schematic_import.py`: lê o PDF da lista de endereços (FIBRO/EPLAN, folhas MAG I/O) com pypdf vendorizado em `vendor/`.
- `summary_view.py`, `ladder_view.py`: resumo do técnico e desenho do ladder.
- `signal_comments.py`: comentário de cada sinal no gráfico do ladder, sempre com a origem.
- `user_comments.py`: comentários escritos pelo técnico (dois cliques no sinal), em `data/my_comments.json`; não apagar ao refazer o banco.
- `alarm_notes.py`: notas do técnico por alarme, em `data/my_alarm_notes.json`; não apagar ao refazer o banco.
- `sensor_pictures.py`, pasta `pictures/`: figuras com a posição dos sensores (fixações OP20.1/20.2/20.3; a OP20.4 não tem esses sensores). Só mostrar sensor que existe no desenho elétrico da máquina.
- `alarm_hints.py`: completa os alarmes que só dizem "FAULT GENERAL" com os sinais do ladder, entre [colchetes]; o texto original fica em `raw_message`.
- `check_list.py`: lista "WHAT TO CHECK"; `pdf_export.py`: botão Save PDF; `make_portable.py` / `Build_Portable.cmd`: pasta `FirstCheck_Portable` na raiz (gerada; refazer depois de mudar código ou banco).
- `make_exe.py` / `Build_Exe.cmd`, `exe_launcher.cs`: um só arquivo `FirstCheck.exe` na raiz, com programa, Python, bancos e desenhos (gerado a partir da pasta portátil; refazer junto com ela). Na primeira vez extrai para `%LOCALAPPDATA%\Barros_Industrial_Diagnostics\<versão>`; comentários e notas do técnico ficam em `my_data` ao lado e nunca são apagados por um exe novo.
- `parts_import.py`, `parts_db.py`, `parts_view.py`: aba "Spare parts" (lista de peças dos desenhos das 13 MAG; os portais não têm lista). Banco separado `data/barros_parts.sqlite3`, refeito por `Build_Parts.cmd`.
- `alarm_parts.py`: código da peça no "WHAT TO CHECK" do alarme. Só correspondência certa; na dúvida, não mostrar.
- `open_page.py`: abre o PDF na página certa (o Windows perde o `#page=` se abrir o arquivo sozinho); usar sempre este, nunca `webbrowser.open`.
- `app_export.py`, `build_android.py` / `Build_Android.cmd`, pasta `android/`: app Android só de visualização; gera os APKs em `FirstCheck_Android` na raiz (refazer depois de mudar banco, comentários ou telas). Ferramentas em `_android_tools`; chave de assinatura em `_android_key` (nunca apagar nem compartilhar).
- `theme.py`: cores, fontes e estilos da janela (mudar o visual só aqui). Visual novo aprovado pelo Daniel em 2026-12-28 (`Preview\barros_design_preview.html`), igual no Android (`android/www/style.css` e `look.js`): escuro ou claro e cinco cores, número do alarme grande, um idioma por vez, "WHAT TO CHECK" primeiro. A escolha fica em `data/my_look.json`.
- `maximo_link.py` / `Build_Maximo.cmd`: item do Maximo e prateleiras de Södertälje por peça, em `data/barros_maximo.sqlite3`. Só lê o catálogo do Maximo Search deste PC. Liga só com código e fabricante iguais; desenho sem fabricante aparece com o aviso "check before ordering"; não há quantidade em estoque. Para atualizar: atualizar o Maximo Search, rodar `Build_Maximo.cmd` e refazer portátil, exe e APKs.
- `system_bits.py`: bits de sistema.
- `text_repair.py`: reparo de caracteres perdidos (å, ä, ö, ü, ß) com listas de palavras.
- `usage_index.py`, `picture_import.py`: índice de uso e importação de imagem.
- `product.py`: nome, versão e crédito, só aqui (o `test_product.py` confere os textos do Android). Não mudar o pacote Android `com.barros.viewer`, a pasta `%LOCALAPPDATA%\Barros_Industrial_Diagnostics` nem os nomes dos bancos: a atualização precisa achar as notas do técnico.
- `release.py` / `Build_Release.cmd`: entrega completa em um comando (testes, bancos, cobertura, portátil, exe e APKs). `--keep-databases` se só o programa mudou. Se algum alarme se perder, ele para e devolve os bancos antigos; `--accept-losses` só depois de conferir a lista.
- `coverage.py`: cobertura por máquina, comparada alarme por alarme com a última entrega. Pasta `FirstCheck_Release` na raiz: `coverage.html`, `release.json` e a lista da última entrega (não apagar).
- `machine_db.py`: monta e lê o banco pronto `data/barros_machines.sqlite3` (24 máquinas; `Build_Database.cmd` refaz).
- `sectors.py`: setores CH2 e CH3, cada um com seu banco de máquinas e de peças. `diagnostics.py` abre a escolha de setor (`choose_sector`) e depois a janela (`run_window`).
- Siemens (SIMATIC Manager): `s7_code.py` (decodifica o MC7), `s7_project.py` (lê a pasta do projeto), `s7_logic.py` (segue o programa a partir dos OBs e escreve a condição de cada bit), `grob_drawing.py` (entradas/saídas e lista de peças do PDF GROB), `s7_import.py` / `Build_CH3.cmd` (monta `data/barros_ch3.sqlite3` e `barros_ch3_parts.sqlite3`).
- Pasta `CH3\SVnnnnn_GROB` na raiz: `SIMATIC` (cópia de `ombstx` e `YDBs`), `Schematic` (PDF), `Texts` (UDT_Alarme_SW/UK/GR.AWL, opcional), `SOURCES.txt` (de qual backup veio cada cópia). O comentário do projeto pode estar em alemão, inglês ou sueco. O desenho da SV94525 é em alemão.
- TIA Portal V15.1: `tia_project.py` (lê a exportação), `tia_logic.py` (segue LAD, FBD, GRAPH, SCL e STL simples a partir dos OBs), `tia_import.py` (alarmes, textos, entradas/saídas), `tia_drawing.py` (desenhos e listas de peças Ecoclean, Jenoptik, Zeiss e Marposs). O `s7_import.py` chama esse leitor para as pastas `CH3\SVnnnnn_TIA`: `Project`, `Export` (e `Export.zip`), `Schematic`, `SOURCES.txt`. Exportação feita na VM `TIA_15.1` com `CH3\_tia_export` (só cópia, nunca salva).
- Alarmes TIA: bits com texto do bloco de alarmes: `DB0126_MG_DIAGNOSTIC` (Marposs), `LTLL_Alarm` (Ecoclean), `DB_Messages` (Jenoptik), `DB_Errors_and_Warnings` (Zeiss).
- `nc_alarms.py`: alarmes ligados pelo programa NC (SETAL, ex.: 66538), com programa, número N e condições. Mostra também os sinais do PLC que o alarme usa (ligação lida das chamadas do `FC21`, nunca suposta; a aba Ladder desenha esses sinais) e os valores escritos no NC; manter curto (Daniel, 2026-12-23). Lê `CH3\SVnnnnn_GROB\NC` (pastas NC do backup, sem Dokumentation) e `Texts\oem_alarms_sve/eng/deu.ts`. O alarme em si não tem ladder.
- `alarm_server.py`: segunda lista de alarmes das GROB, `DB126` (704000 em diante, ex.: 704606). A ligação critério → alarme vem do campo `adress_in_alarmDB` do DB do diagrama, nunca do bloco protegido (FC168/FC170). Texto sem ligação fica com o status `Not linked`: escondido, e a busca pelo número exato diz o motivo.
- Alarmes ligados por byte ou palavra inteira (2026-12-25, pente fino nos backups): o `s7_logic.py` segue a cópia pela saída de um bloco chamado, por palavra local e pelo DB próprio; número de erro que escolhe o bit vira um alarme por número (`numbered_alarms`); palavras de resultado de bloco protegido ligam pelo comentário "criteria 1-32" (`alarm_server.py`). Duas origens possíveis: não mostrar. TIA: bit sem texto no bloco usa o texto do painel (`panel_places`), só se o programa usa o bit.
- Esteiras das GROB (2026-12-25, ex.: 752061): o número 126 chega ao FC170 por um parâmetro (`DB_Fault`) de um bloco aberto; o `s7_logic.py` leva o número junto (`numbers`). Alarme `Not linked` continua fora dos filtros, mas a busca pelo número exato mostra o alarme com o aviso `NO_LINK` (Windows e Android): a foto de uma máquina mostrou que ele pode acontecer.
- Antes de listar o código de um bloco, conferir `Block.protected`; se for protegido, não listar.
- Endereço no PLC (TIA): bloco padrão mostra `DBn.DBXx.y`; bloco otimizado (Ecoclean, Marposs) não tem DBX, mostrar o nome do TIA (`"LTLL_Alarm".Fault[434]`). Nunca inventar endereço.
- Bloco protegido: nunca tentar abrir a proteção; mostrar que a lógica não está disponível.
- Siemens do CH2 (2026-12-23): pastas `SVnnnnn_LEHNERT`, `_VIVERK`, `_BAYER` na raiz, montadas pelo `Build_Database.cmd` junto com as Fanuc. `hmi_texts.py` (textos do painel WinCC flexible, arquivo `.hmi`), `s7_alarms.py` (alarmes Lehnert/Viverk/Bayer e sinais entregues a bloco protegido), `eplan_drawing.py` (desenhos e peças). Bayer: número = 700000 + bit do DB126, texto = título da network (o texto da tela não está no backup). Viverk: desenho é só imagem, `Schematic\sheets.csv` tem as folhas.
- App Android: tem os dois setores (`app_export.export_all`).
- `test_*.py`: testes unitários.

## Próximos passos
1. (feito) Importar mnemonics LADDER-III (UTF-8, texto puro) de cada máquina em `D:\APPS\FirstCheck\<máquina>\` (até 2026-12-28 a pasta era `D:\Barros Diagnostic Tool`, hoje um atalho).
2. (feito) Montar um banco por máquina com alarmes e entradas/saídas, de origem Fanuc, com campo "origin" para receber Siemens depois.
3. Versão de visualização só de leitura: lista de alarmes e aba de entradas/saídas, lendo desse banco.
4. Siemens: 41 GROB do CH3 prontas no PC (2026-12-23). As 5 Siemens do CH2 e os setores no app Android: feito em 2026-12-23. TIA V15.1 (feito em 2026-12-23): as 10 no banco: SV94534 e 43 (Ecoclean), 36 (Jenoptik), 37 e 47 (Zeiss), 38, 48, 51, 53 e 54 (Marposs). A SV94551 foi compilada por inteiro pelo Daniel no TIA da VM, só na cópia, porque o backup tinha 113 blocos sem compilar. SV94501, 44, 49, 50 e 57 são robôs (Daniel, 2026-12-23): não entram.

## Como rodar
Entrar antes na pasta do código (a partir da raiz):
`Set-Location "Barros_Industrial_Diagnostics_v0_14_claude_code_1\Barros_Industrial_Diagnostics_v0_14_claude_code"`

- Na raiz: `FirstCheck.cmd` abre o programa com as máquinas prontas.
- `python diagnostics.py` (ou `Start_FirstCheck.cmd` no Windows).
- Testes: `python -m pytest` ou `python -m unittest`.

## Montar numa cópia (Orchestrator)
- Na pasta do código: `python prepare_copy.py` uma vez (traz os bancos, as notas e a lista da última entrega) e depois `python release.py --keep-databases`. O resultado fica na raiz da cópia.
- Desenhos, ferramentas e a chave são lidos de `D:\APPS\FirstCheck`; nunca copiar a chave nem pôr no Git.
- Refazer os bancos (`Build_Database.cmd`, `Build_CH3.cmd`) só na pasta original: os backups das máquinas estão lá.
- Há duas versões: a 0.14 (pasta acima) e a 0.15 em `FirstCheck_0.15\source`. Mudança de montagem: fazer nas duas.
