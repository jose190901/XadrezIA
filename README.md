# Xadrez IA

Jogo de xadrez desktop (Windows) com uma IA que **aprende e evolui** — 100% local, sem internet, sem servidor, sem site.

- **Jogo**: interface Tkinter (clique na peça e na casa de destino), lances em SAN, desfazer, girar tabuleiro, jogar de brancas ou pretas.
- **IA**: busca negamax com poda alfa-beta, quiescência e aprofundamento iterativo sobre uma avaliação linear com 12 características posicionais + material.
- **Aprendizado**: TD(λ) sobre as posições de cada partida (incluindo as suas); pesos ajustados por gradiente; o nível sobe de 1 a 8 conforme as atualizações (15 / 60 / 150 / 400 / 900 / 2000 / 4000).
- **Automação**: tarefa agendada do Windows (`XadrezIA-Treino`) roda self-play diariamente às 20:00 sem janela; trava entre processos para nunca corromper o `model.json`.
- **Modo texto**: `python -m engine.launcher --cli`.

## Rodar

```bat
pip install -r requirements.txt
cd project
python -m engine.launcher          :: abre a janela do jogo
python -m engine.launcher --cli    :: jogo em modo texto
python -m engine.launcher --train --minutes 5
python tests\test_engine.py
```

Ou, no Windows, dê dois cliques em `Xadrez IA.vbs` (abre sem console).

## Estrutura

```
XadrezIA\
  Xadrez IA.vbs               abre o jogo sem janela de console
  memory\model.json           cerebro da IA (pesos + estatisticas)
  logs\                       registros do treino
  project\
    engine\                   motor, avaliacao, busca, aprendizado, self-play, CLI
    gui\app.py                interface Tkinter
    automation\               scripts do treino agendado
    tests\test_engine.py      testes
```

Documentação completa (em português): [LEIA-ME.md](LEIA-ME.md).
