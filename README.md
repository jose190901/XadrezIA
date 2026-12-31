# Xadrez IA

Jogo de xadrez local (Windows) com interface **estilo chess.com** e uma IA que **aprende e evolui** — 100% offline, sem internet.

## Novidades da v3

- **Peças do tamanho do tabuleiro**: as peças do chess.com (Neo) preenchem a casa inteira, como no site.
- **Só o último lance marcado**: nada de bolinhas, anéis, seleção ou xeque no tabuleiro — apenas o destaque amarelo do último lance.
- **Barra de vantagem opcional**: em *Configurações* dá para **desligar a barra de avaliação**.
- **Avaliação em tempo real (Stockfish)**: em *Configurações* dá para ligar/desligar; com ela ligada, cada lance é avaliado pelo Stockfish 19 (profundidade 12) e a barra mostra `+0.3`, `-1.2`, `+M4`...
- **Dica do Stockfish**: o botão de dica pede o melhor lance ao Stockfish (profundidade 14).
- **Análise de cada partida**: ao terminar (xeque-mate, desistência, tempo...), o Stockfish analisa lance a lance: precisão, rating estimado, classificação de cada lance (Ótimo, Excelente, Bom, Imprecisão, Erro, Erro grave), gráfico de avaliação e lista de lances.
- **Progresso e linha do tempo de rating**: a aba **Progresso** mostra rating atual, melhor rating, partidas analisadas, V/E/D, um **gráfico de rating ao longo das partidas** e a tabela das últimas 100 partidas. Cada partida finalizada vira um ponto no gráfico.

## Stockfish (GPLv3)

O executável do Stockfish 19 é grande (~100 MB) para o GitHub, então **não** vai no repositório. Ele fica em `engines\stockfish\` (a pasta já tem a licença `Copying.txt` e os créditos). Para reinstalar em outra máquina:

```powershell
# baixa o Stockfish 19 oficial para Windows (x86-64) e descompacta em engines\stockfish
powershell -ExecutionPolicy Bypass -File tools\baixar_stockfish.ps1
```

Sem o Stockfish o jogo continua funcionando: a barra usa a avaliação rápida do motor WASM e a análise pós-jogo fica indisponível.

## Rodar

```bat
pip install -r requirements.txt
cd project
python -m server.app              :: inicia o servidor e abre a janela do jogo (Edge em modo app)
python -m server.app --no-browser :: so o servidor em http://127.0.0.1:8765/
python tests\test_engine.py
python tests\test_stockfish.py
```

Ou dê dois cliques em `Xadrez IA.vbs` (ou no atalho **Xadrez IA** na Área de Trabalho).

## Estrutura

```
XadrezIA\
  Xadrez IA.vbs               abre o jogo sem janela de console
  memory\model.json           cerebro da IA (pesos + estatisticas)
  memory\rating.json          historico de rating (gerado ao jogar)
  engines\stockfish\          Stockfish 19 local (exe fora do git; licenca GPLv3)
  engines\                    motores nativos: Rust (core + WASM), C++ (CLI), C# (porta)
  frontend\                   interface (HTML/CSS/JS) + assets do chess.com
  project\
    server\app.py             servidor local (HTTP + API + aprendizado)
    server\sf.py              integracao Stockfish (avaliacao, analise, rating)
    engine\                   avaliacao, busca, aprendizado, self-play, automacao
    tests\test_engine.py      testes da IA que evolui
    tests\test_stockfish.py   testes da integracao Stockfish
  tools\baixar_stockfish.ps1  baixa o Stockfish 19 para engines\stockfish
```

Documentação completa (em português): [LEIA-ME.md](LEIA-ME.md).
