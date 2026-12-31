# Xadrez IA

Jogo de xadrez local (Windows) com interface **estilo chess.com** e uma IA que **aprende e evolui** — 100% offline, sem internet.

- **Tabuleiro**: peças e sons oficiais do chess.com (Neo), destaque do último lance, lances legais, xeque, coordenadas, girar tabuleiro, relógio de 10 minutos, desfazer e dica do motor.
- **IA**: motor Rust compilado para WebAssembly (roda no navegador) + servidor Python com o modelo TD(lambda) que aprende a cada partida.
- **Níveis**: Iniciante, Aprendiz, Clube, Expert e Mestre.
- **Treino**: a IA joga contra si mesma pelo painel "Treinar IA" ou pela automação agendada do Windows (`XadrezIA-Treino`, diária às 20:00).
- **Puzzles**: táticos de mate em 1.

## Rodar

```bat
pip install -r requirements.txt
cd project
python -m server.app              :: inicia o servidor e abre a janela do jogo (Edge em modo app)
python -m server.app --no-browser :: so o servidor em http://127.0.0.1:8765/
python tests\test_engine.py
```

Ou dê dois cliques em `Xadrez IA.vbs` (ou no atalho **Xadrez IA** na Área de Trabalho).

## Estrutura

```
XadrezIA\
  Xadrez IA.vbs               abre o jogo sem janela de console
  memory\model.json           cerebro da IA (pesos + estatisticas)
  logs\                       registros do treino
  engines\                    motores nativos: Rust (core + WASM), C++ (CLI), C# (porta)
  frontend\                   interface (HTML/CSS/JS) + assets do chess.com
  project\
    server\app.py             servidor local (HTTP + API + aprendizado)
    engine\                   avaliacao, busca, aprendizado, self-play, automacao
    gui\app.py                interface Tkinter (alternativa)
    automation\               scripts do treino agendado
    tests\test_engine.py      testes
```

Documentação completa (em português): [LEIA-ME.md](LEIA-ME.md).
