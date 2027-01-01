# Xadrez IA

Jogo de xadrez local (Windows) com interface **estilo chess.com** e uma IA que **aprende e evolui** — 100% offline, sem internet.

## Novidades da v4

- **IA mais inteligente (Stockfish 19)**: o rating escolhido na linha do tempo (100 a 2900) limita a for?a real do motor (Elo/Skill) ? de Iniciante a Grande Mestre a IA ? advers?ria de verdade.
- **Linha do tempo de rating 100?2900**: deslize para escolher o n?vel (passo 10); o nome do n?vel aparece ao vivo.
- **Avalia??o e classifica??o em tempo real**: o Stockfish 19 (profundidade 12, MultiPV, determin?stico) classifica cada lance; o s?mbolo aparece **antes** do lance no hist?rico, como no chess.com.
- **11 s?mbolos do chess.com**: `!!` Brilhante, `!` ?timo, `?` Melhor, `?` Excelente, `?` Bom, `?` Teoria, `?` For?ado, `?` Perdido, `!?` Imprecis?o, `?` Erro, `??` Erro grave ? com a legenda completa na aba **An?lise**.
- **Setas laranja**: segure o bot?o direito e arraste para desenhar v?rias setas; clicar com o esquerdo ou jogar um lance apaga todas. A dica desenha a seta do melhor lance do Stockfish no tabuleiro.
- **Sons suaves de madeira**: os 9 sons das pe?as foram refeitos (WAV suave).
- **Aba An?lise** substitui puzzles e "aprender": avalia??o, melhor lance, linha principal, profundidade e legenda em tempo real.
- **An?lise p?s-partida**: o Stockfish analisa a partida inteira (precis?o, rating estimado, gr?fico e classifica??o de cada lance) e o resultado entra na linha do tempo de rating da aba **Progresso** (100+ partidas).
- **Configura??es**: barra de vantagem liga/desliga e avalia??o em tempo real (Stockfish) liga/desliga.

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
