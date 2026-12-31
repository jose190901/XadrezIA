// Puzzles "mate em um" (posicoes FEN) carregados na aba Puzzles.
// Todas as posicoes foram validadas com python-chess: existe exatamente um lance de mate.
export const PUZZLES = [
  { id: 1, title: 'Corredor', fen: '6k1/5ppp/8/8/8/8/8/R3K3 w - - 0 1', hint: 'A torre decide pela primeira fileira.' },
  { id: 2, title: 'Dama na esquina', fen: '6k1/5ppp/8/8/8/8/8/1Q4K1 w - - 0 1', hint: 'Dama + rei cobrindo a fuga.' },
  { id: 3, title: 'Dama e peao', fen: '8/8/7p/8/Q7/8/5K1k/8 w - - 0 1', hint: 'O rei preto esta encurralado perto da dama.' },
  { id: 4, title: 'Duas torres', fen: '6k1/5ppp/8/8/8/8/8/1R3RK1 w - - 0 1', hint: 'Xeque na oitava, mas qual torre?' },
  { id: 5, title: 'Rainha e bispo', fen: 'r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5Q2/PPPP1PPP/RNB1K1NR w KQkq - 4 4', hint: 'Mate do pastor.' },
  { id: 6, title: 'Coroacao real', fen: '6k1/1Q6/5K2/8/8/8/p7/8 w - - 0 1', hint: 'A rainha procura a oitava fileira.' },
];
