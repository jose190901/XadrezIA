# Xadrez IA — jogo de xadrez com uma IA que aprende sozinha

Pasta: `C:\Users\marci\Documents\XadrezIA`

Aplicativo desktop 100% local (sem internet). A interface é uma página local servida pelo servidor Python em `http://127.0.0.1:8765/` e aberta numa janela do Edge em modo aplicativo — visual estilo chess.com, com as peças Neo e os sons oficiais do chess.com.

C?digo-fonte: reposit?rio p?blico no GitHub (`https://github.com/jose190901/XadrezIA`).

## Como jogar

1. D? dois cliques no atalho **Xadrez IA** (na ?rea de Trabalho) ou em `Xadrez IA.vbs` dentro desta pasta.
2. O jogo abre em uma janela pr?pria. Clique numa pe?a sua e depois na casa de destino ? ou arraste.
3. A IA responde automaticamente. Pe?o que chega ? ?ltima fila abre o seletor de promo??o.
4. Para desenhar setas, **segure o bot?o direito** e arraste sobre o tabuleiro: cada arrasto cria uma seta laranja no estilo chess.com e d? para fazer v?rias ao mesmo tempo. Elas somem ao clicar com o esquerdo ou ao fazer um lance.
5. **Dica** mostra a seta do melhor lance do Stockfish no tabuleiro (e o s?mbolo do lance na lista).


Painel esquerdo: linha do tempo de rating da IA (**100 a 2900**, de Iniciante a Grande Mestre, passo 10), **Novo jogo** (escolhe lado, rating, rel?gio de 10 minutos), **Desfazer**, **Dica**, **Girar tabuleiro**, **Treinar IA** e **Sons**.

Abas: **Jogar** (partida), **An?lise** (avalia??o em tempo real e s?mbolos do Stockfish), **Progresso** (linha do tempo do seu rating) e **Motor** (for?a da IA estudada). Na barra do tabuleiro ficam a avalia??o em pe?es, as pe?as capturadas, a nota??o e o status. O painel direito mostra o placar, o hist?rico de lances com o s?mbolo de classifica??o na frente de cada lance e o progresso de aprendizado.

## Avalia??o em tempo real e s?mbolos (Stockfish)

- Cada lance seu ? classificado em tempo real pelo **Stockfish 19** (profundidade 12, busca MultiPV) e o s?mbolo aparece **antes do lance** no hist?rico, igual ao chess.com.
- Classifica??es poss?veis: `!!` Brilhante, `!` ?timo, `?` Melhor, `?` Excelente, `?` Bom, `?` Teoria, `?` For?ado, `?` Perdido, `!?` Imprecis?o, `?` Erro, `??` Erro grave.
- Crit?rios: Brilhante = sacrif?cio correto que muda o jogo; ?timo = melhor lance quando a 2? op??o ? muito pior; Melhor = a primeira escolha do Stockfish; Excelente = quase t?o bom quanto o melhor (perde at? ~15 centipe?es ou empata com o melhor); Bom = lance s?lido (perde at? 6%); Teoria = abertura consagrada; For?ado = era o ?nico lance legal; Perdido = deixou escapar uma vit?ria; Imprecis?o = perde 6% a 10% de chances; Erro = 10% a 20%; Erro grave = mais de 20%.
- A an?lise ? determin?stica: o hash do Stockfish ? limpo e cada posi??o ? analisada em profundidade fixa, ent?o o mesmo lance numa mesma posi??o recebe sempre o mesmo s?mbolo.
- A aba **An?lise** mostra o s?mbolo do ?ltimo lance, o melhor lance, a linha principal (PV), a profundidade, a barra de vantagem e a legenda completa das 11 classifica??es.
- Ao terminar a partida, o Stockfish analisa todos os lances e mostra precis?o, rating estimado, gr?fico de avalia??o e a lista classificada ? e o ponto entra na linha do tempo de rating.

## Como a IA aprende (e evolui)

- Avalia??o: modelo linear com 12 caracter?sticas posicionais + material cl?ssico, no motor Rust (compilado para WebAssembly e usado pelo navegador).
- Busca: negamax com poda alfa-beta, ordena??o de lances, quiesc?ncia e aprofundamento iterativo.
- Aprendizado: ap?s cada partida (sua partida tamb?m!) as posi??es s?o usadas como dados de treino com TD(lambda) e o resultado final como alvo; os pesos s?o ajustados por descida de gradiente.
- A cada 15 / 60 / 150 / 400 / 900 / 2000 / 4000 atualiza??es o n?vel sobe (1 a 8) e a IA passa a buscar mais fundo e pensar mais tempo.
- No modo **Stockfish** (rating 100?2900) a for?a da IA ? limitada por Elo/Skill(a pedido do rating escolhido) ? do n?vel Iniciante ao Grande Mestre.

Tudo fica salvo em `C:\Users\marci\Documents\XadrezIA\memory\model.json` (pesos, contadores, estat?sticas). O `model.json` nasce com treino inicial e continua evoluindo: **n?vel 7, 3500+ atualiza??es, 32+ partidas de self-play**.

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

Rotas da API local: `GET /api/ping` (vers?o 4.0 e vers?o do Stockfish), `GET /api/status`, `GET /api/train/status`, `POST /api/move`, `POST /api/classify`, `POST /api/eval`, `POST /api/analyze`, `POST /api/game/end`, `POST /api/train/start`, `POST /api/train/stop`, `POST /api/benchmark`, `POST /api/quit`; `/api/rating` (GET/POST) para a linha do tempo. `frontend\src\sound.js` toca os 9 sons suaves (madeira) das jogadas, captura, xeque, roque, vit?ria e derrota.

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

## Novidades da versao 4.0

- **Intelig?ncia da IA com Stockfish 19**: o rating 100?2900 limita a for?a real do motor (Elo/Skill), ent?o desde o n?vel Iniciante at? o Grande Mestre a IA ? uma advers?ria de verdade.
- **Linha do tempo de rating**: deslize de 100 a 2900 (passo 10) na barra do painel ou no modal **Novo jogo**; nomes de Iniciante a Grande Mestre aparecem ao vivo.
- **Avalia??o em tempo real**: a cada lance o Stockfish 19 (profundidade 12, MultiPV, an?lise determin?stica) classifica o lance e a aba **An?lise** mostra o valor, o melhor lance, a linha principal, a profundidade e a legenda completa.
- **S?mbolo na frente de cada lance**: `!!` Brilhante, `!` ?timo, `?` Melhor, `?` Excelente, `?` Bom, `?` Teoria, `?` For?ado, `?` Perdido, `!?` Imprecis?o, `?` Erro, `??` Erro grave ? exatamente os 11 s?mbolos do chess.com, aplicados no hist?rico em tempo real.
- **Setas laranja estilo chess.com**: segure o bot?o direito e arraste para desenhar quantas setas quiser; clicar com o esquerdo ou jogar um lance apaga todas. A dica do Stockfish desenha a seta do melhor lance no tabuleiro (e persiste at? o pr?ximo lance ou clique).
- **Sons suaves de madeira**: os 9 sons das pe?as foram refeitos (WAV suave, sem o som "demon?aco" anterior).
- **Aba An?lise** substitui os puzzles e a aba de aprender: foco total em avalia??o e classifica??o em tempo real.
- **An?lise p?s-partida**: ao terminar cada partida o Stockfish analisa todos os lances e mostra precis?o, rating estimado, gr?fico de avalia??o e lista classificada; o ponto entra na linha do tempo de rating (aba **Progresso**).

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

Com o Stockfish instalado, rode tambem `python -m unittest tests.test_stockfish` (ou `python tests\test_stockfish.py`): 11 verificacoes (classificacao de lances, probabilidade de vitoria, precisao, estimativa de rating e analise de uma partida com Stockfish).
