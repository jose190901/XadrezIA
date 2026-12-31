# Xadrez IA — jogo de xadrez com uma IA que aprende sozinha

Pasta: `C:\Users\marci\Documents\XadrezIA`

Aplicativo desktop 100% local (sem internet). A interface é uma página local servida pelo servidor Python em `http://127.0.0.1:8765/` e aberta numa janela do Edge em modo aplicativo — visual estilo chess.com, com as peças Neo e os sons oficiais do chess.com.

Código-fonte: repositório privado no GitHub (`jose190901/XadrezIA`).

## Como jogar

1. Dê dois cliques no atalho **Xadrez IA** (na Área de Trabalho) ou em `Xadrez IA.vbs` dentro desta pasta.
2. O jogo abre em uma janela própria. Clique numa peça sua e depois na casa de destino — ou arraste. As casas possíveis aparecem com um ponto verde.
3. A IA responde automaticamente. Peão que chega à última fila abre o seletor de promoção.

Painel esquerdo: níveis (Iniciante, Aprendiz, Clube, Expert, Mestre), **Novo jogo** (escolhe lado, nível, relógio de 10 minutos), **Desfazer**, **Dica**, **Girar tabuleiro**, **Treinar IA** e **Sons**.

Barra do tabuleiro: avaliação em peões, capturadas, lances em notação e status. O painel direito mostra o placar da IA, o histórico de lances e o progresso de aprendizado.

Se já existir um servidor rodando na porta 8765, dar dois cliques de novo apenas abre outra janela do jogo.

## Como a IA aprende (e evolui)

- Avaliação: modelo linear com 12 características posicionais + material clássico, no motor Rust (compilado para WebAssembly e usado pelo navegador).
- Busca: negamax com poda alfa-beta, ordenação de lances, quiescência e aprofundamento iterativo.
- Aprendizado: após cada partida (sua partida também!) as posições são usadas como dados de treino com TD(lambda) e o resultado final como alvo; os pesos são ajustados por descida de gradiente.
- A cada 15 / 60 / 150 / 400 / 900 / 2000 / 4000 atualizações o nível sobe (1 a 8) e a IA passa a buscar mais fundo e pensar mais tempo.

Tudo fica salvo em `C:\Users\marci\Documents\XadrezIA\memory\model.json` (pesos, contadores, estatísticas). O `model.json` nasce com treino inicial e continua evoluindo: **nível 7, 3500+ atualizações, 32+ partidas de self-play**.

## Arquitetura

```
engines\rust        motor de regras + busca + avaliação em Rust (crate cdylib + rlib; gera xadrezia_core.dll e frontend\assets\wasm\xadrezia_core.wasm)
engines\cpp         ponte C++ (xadrezia_cpp.exe: perft, bench, eval, moves)
engines\cs          porta C# do motor (XadrezIA.Cli)
project\engine      aprendizado, self-play, automação, GUI Tkinter alternativa
project\server      servidor Python local: estáticos do frontend, /api/status, /api/move, /api/game/end, /api/train/*, /api/benchmark, /api/quit
frontend            UI (HTML/CSS/JS): index.html, src\*.js, src\style.css, assets\pieces (PNG), assets\sounds (WAV), assets\wasm
```

Rotas da API local: `GET /api/ping`, `GET /api/status`, `GET /api/train/status`, `POST /api/move`, `POST /api/game/end`, `POST /api/train/start`, `POST /api/train/stop`, `POST /api/benchmark`, `POST /api/quit`.

## Automação: treino em segundo plano

Tarefa agendada do Windows **XadrezIA-Treino**:

- Dispara todos os dias às 20:00 (`wscript project\automation\train_hidden.vbs`).
- Roda `pythonw -m engine.launcher --train --minutes 5` sem janela de console, inclusive com o jogo fechado.
- Resultados em `logs\automation.log` e `logs\automation_runs.jsonl`.
- Trava entre processos (`memory\train.lock`): dois treinos nunca sobrescrevem o modelo ao mesmo tempo.

Para treinar agora: painel "Treinar IA" no jogo, ou `schtasks /Run /TN "XadrezIA-Treino"`.

## Alternativas (modo texto e janela Tkinter)

No Prompt de Comando, dentro de `project`:

```
python -m engine.launcher --cli     :: jogo em modo texto (UCI: e2e4, g1f3; comandos: estado, dica, sair)
python -m engine.launcher           :: abre a janela Tkinter antiga
python -m server.app --no-browser   :: só o servidor, abra http://127.0.0.1:8765/ no navegador
```

## Novidades da versao 3.0 (Stockfish)

- **Pecas do tamanho do tabuleiro**: arte Neo recortada e ampliada para preencher quase toda a casa.
- **Marcacoes**: so o ultimo lance fica destacado (como no chess.com); pontos de lances possiveis, selecao e xeque foram removidos do tabuleiro.
- **Barra de vantagem opcional**: Configuracoes > "Mostrar barra de avaliacao" liga/desliga a barra.
- **Avaliacao em tempo real**: Configuracoes > "Avaliacao em tempo real (Stockfish)" — o badge de vantagem passa a ser calculado pelo Stockfish 19 (profundidade 12) a cada lance; o botao de dica tambem usa o Stockfish.
- **Analise pos-partida**: ao terminar cada partida, o Stockfish analisa todos os lances e mostra precisao, rating estimado, grafico de avaliacao no modal e marca cada lance (Otimo, Excelente, Bom, Imprecisao, Erro, Erro grave).
- **Progresso e linha do tempo de rating**: aba "Progresso" com rating atual, melhor, partidas analisadas, V/E/D e um grafico SVG do rating ao longo do tempo (100+ partidas). Os dados ficam em `memory/rating.json` (fora do git).
- **API**: `/api/eval`, `/api/analyze`, `/api/rating` (GET/POST); `/api/ping` informa se o Stockfish esta disponivel.

### Stockfish

O executavel (~80 MB) nao vai para o GitHub (limite de 100 MB por arquivo). Para reinstalar em outra maquina:

```
powershell -ExecutionPolicy Bypass -File tools\baixar_stockfish.ps1
```

Ele baixa o Stockfish 19 oficial para `engines\stockfish`. Licenca GPLv3: os textos `Copying.txt`, `AUTHORS` e `README.md` ficam versionados. Sem o executavel o jogo continua funcionando com a IA Rust (WASM/local) e o aprendizado proprio.

## Testes

```
cd C:\Users\marci\Documents\XadrezIA\project
python tests\test_engine.py
```

10 verificações (avaliação, material, mate em 1, lances legais, aprendizado, níveis, persistência, controlador, recarga entre processos, busca com tempo esgotado). Também há `cargo test --release` em `engines\rust`.

Com o Stockfish instalado, rode tambem `python tests\test_stockfish.py`: 7 verificacoes (classificacao de lances, probabilidade de vitoria, precisao, estimativa de rating e analise de uma partida com Stockfish).
