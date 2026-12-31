# Xadrez IA — jogo de xadrez com uma IA que aprende sozinha

Pasta: `C:\Users\marci\Documents\XadrezIA`

Aplicativo desktop 100% local (sem site, sem internet, sem servidor). Foi feito com Python + Tkinter e a biblioteca `python-chess`.

Código-fonte: repositório privado no GitHub (veja `README.md`).

## Como jogar

1. Dê dois cliques no atalho **Xadrez IA** (na Área de Trabalho) ou em `Xadrez IA.vbs` dentro desta pasta.
2. Clique numa peça sua e depois na casa de destino. As casas possíveis aparecem com um ponto verde.
3. A IA responde automaticamente. Peão que chega à última fila vira dama (promoção automática).

Botões da janela:

| Botão | O que faz |
|---|---|
| Nova partida (brancas) | Você joga de brancas contra a IA (pretas) |
| Nova partida (pretas) | A IA abre de brancas |
| Desfazer lance | Volta um par de lances (seu + resposta da IA) |
| Girar tabuleiro | Inverte o tabuleiro |
| Treinar agora (self-play) | A IA joga contra si mesma por 1 minuto e aprende (roda em segundo plano) |
| Recarregar modelo | Lê de novo o `model.json` (útil depois que a automação treinou) |

O painel direito mostra: nível da IA, número de atualizações de aprendizado, partidas (vitórias da IA / suas / empates), avaliação atual em peões, percentual para o próximo nível e o histórico de lances em notação SAN.

## Como a IA aprende (e evolui)

- Avaliação: modelo linear com 12 características posicionais (estrutura de peões, peões isolados/dobrados/passados, escudo do rei, mobilidade, par de bispos, torres em colunas abertas, centro, desenvolvimento, etc.) + material clássico.
- Busca: negamax com poda alfa-beta, ordenação de lances, busca de quiescência e aprofundamento iterativo.
- Aprendizado: após cada partida (sua partida também!) as posições são usadas como dados de treino com TD(λ) e o resultado final (vitória/empate/derrota) como alvo; os pesos são ajustados por descida de gradiente.
- A cada 15 / 60 / 150 / 400 / 900 / 2000 / 4000 atualizações o nível sobe (1 a 8) e a IA passa a buscar mais fundo e pensar mais tempo.

Tudo fica salvo em `C:\Users\marci\Documents\XadrezIA\memory\model.json` (pesos, contadores, estatísticas). O `model.json` já nasce com o treino inicial: **nível 7**, 2862 atualizações e 24 partidas de self-play (todas empates — nesse tempo de 5 segundos por lance a IA não consegue converter vantagem em mate contra si mesma). Um benchmark rápido com o motor atual de pretas contra lances aleatórios deu 4 vitórias em 4 partidas.

## Automação: treino em segundo plano

Foi criada a tarefa agendada do Windows **XadrezIA-Treino**:

- Dispara todos os dias às 20:00 (wscript `project\automation\train_hidden.vbs`).
- Roda `pythonw -m engine.launcher --train --minutes 5` sem janela de console, inclusive com o jogo fechado.
- Resultados gravados em `logs\automation.log` e `logs\automation_runs.jsonl` (uma linha JSON por partida, com nível e pesos).
- A janela do jogo, se estiver aberta, recarrega o modelo sozinho quando percebe que o arquivo mudou.
- Trava entre processos (`memory\train.lock`): se já houver um treino rodando (pela automação ou pelo botão), o outro é ignorado — dois processos nunca sobrescrevem o modelo ao mesmo tempo.
- Para rodar um treino manual agora: dê dois cliques em `project\automation\train_now.bat` (janela visível) ou execute:

```
schtasks /Run /TN "XadrezIA-Treino"
```

Ver a tarefa: `schtasks /Query /TN "XadrezIA-Treino" /V /FO LIST`.

## Modo texto (opcional)

No Prompt de Comando, dentro de `C:\Users\marci\Documents\XadrezIA\project`:

```
python -m engine.launcher --cli
```

Você joga de brancas digitando lances em notação UCI (ex.: `e2e4`, `g1f3`). Comandos: `estado`, `dica`, `sair`.

## Testes

```
cd C:\Users\marci\Documents\XadrezIA\project
python tests\test_engine.py
```

10 verificações (avaliação, material, mate em 1, lances legais, aprendizado, níveis, persistência, controlador, recarga entre processos, busca com tempo esgotado).

## Estrutura da pasta

```
XadrezIA\
  LEIA-ME.md                  este arquivo
  Xadrez IA.vbs               atalho que abre o jogo sem console
  memory\model.json           cérebro da IA (pesos + estatísticas)
  logs\                       registros do treino
  project\
    engine\                   motor, avaliação, busca, aprendizado, self-play, CLI
    gui\app.py                interface Tkinter
    automation\               scripts do treino agendado
    tests\test_engine.py      testes
```

Ferramentas instaladas: Python 3.15 (Tk 9 incluso) e pacotes `chess`, `pillow`, `numpy` via pip (veja `requirements.txt` na raiz).
