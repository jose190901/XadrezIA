using System;
using System.Collections.Generic;

namespace XadrezIA.Core;

/// <summary>
/// Tabuleiro minimo de xadrez: geracao de lances legais, Xeque, mate e empates.
/// Espelha o nucleo Rust (engines/rust/src/engine.rs) e a API do python-chess.
/// </summary>
public sealed class Board
{
    public const byte Pawn = 0, Knight = 1, Bishop = 2, Rook = 3, Queen = 4, King = 5;
    public const int WK = 1, WQ = 2, BK = 4, BQ = 8;
    public const string StartFen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1";

    /// <summary>64 casas; -1 vazia, senao (brancas?0:8)+piece.</summary>
    public int[] Squares { get; private set; } = new int[64];
    public bool WhiteToMove { get; private set; } = true;
    public int Castling { get; private set; }
    public int EnPassant { get; private set; } = -1;
    public int HalfMove { get; private set; }
    public int FullMove { get; private set; } = 1;
    private readonly List<(int From, int To, int Promo, int Castling, int Ep)> _history = new();
    private readonly List<int> _repetitionKeys = new();

    public Board(string fen = StartFen)
    {
        Squares = new int[64];
        Array.Fill(Squares, -1);
        ParseFen(fen);
        _repetitionKeys.Add(ZobristHash());
    }

    private Board(Board other)
    {
        Squares = (int[])other.Squares.Clone();
        WhiteToMove = other.WhiteToMove;
        Castling = other.Castling;
        EnPassant = other.EnPassant;
        HalfMove = other.HalfMove;
        FullMove = other.FullMove;
        _history.AddRange(other._history);
        _repetitionKeys.AddRange(other._repetitionKeys);
    }

    public Board Clone() => new(this);

    private void ParseFen(string fen)
    {
        var parts = fen.Trim().Split(' ', StringSplitOptions.RemoveEmptyEntries);
        if (parts.Length < 2) throw new ArgumentException("FEN invalido");
        int rank = 7, file = 0;
        foreach (char c in parts[0])
        {
            if (c == '/') { rank--; file = 0; continue; }
            if (c >= '1' && c <= '8') { file += c - '0'; continue; }
            int piece = char.ToLowerInvariant(c) switch
            {
                'p' => Pawn, 'n' => Knight, 'b' => Bishop, 'r' => Rook, 'q' => Queen, 'k' => King, _ => -1,
            };
            if (piece < 0 || rank < 0 || file > 7) throw new ArgumentException("FEN invalido");
            bool white = char.IsUpper(c);
            Squares[rank * 8 + file] = (white ? 0 : 8) + piece;
            file++;
        }
        WhiteToMove = parts[1] == "w";
        Castling = 0;
        if (parts.Length > 2)
        {
            foreach (char c in parts[2])
                Castling |= c switch { 'K' => WK, 'Q' => WQ, 'k' => BK, 'q' => BQ, _ => 0 };
        }
        EnPassant = -1;
        if (parts.Length > 3 && parts[3].Length == 2)
        {
            int f = parts[3][0] - 'a', r = parts[3][1] - '1';
            if (f >= 0 && f < 8 && r >= 0 && r < 8) EnPassant = r * 8 + f;
        }
        HalfMove = parts.Length > 4 && int.TryParse(parts[4], out var hm) ? hm : 0;
        FullMove = parts.Length > 5 && int.TryParse(parts[5], out var fm) ? fm : 1;
        _history.Clear();
        _repetitionKeys.Clear();
        _repetitionKeys.Add(ZobristHash());
    }

    public string ToFen()
    {
        var sb = new System.Text.StringBuilder();
        for (int r = 7; r >= 0; r--)
        {
            int empty = 0;
            for (int f = 0; f < 8; f++)
            {
                int p = Squares[r * 8 + f];
                if (p < 0) { empty++; continue; }
                if (empty > 0) { sb.Append(empty); empty = 0; }
                char ch = "pnbrqk"[p & 7];
                sb.Append((p & 8) == 0 ? char.ToUpperInvariant(ch) : ch);
            }
            if (empty > 0) sb.Append(empty);
            if (r > 0) sb.Append('/');
        }
        sb.Append(WhiteToMove ? " w " : " b ");
        if (Castling == 0) sb.Append('-');
        else
        {
            if ((Castling & WK) != 0) sb.Append('K');
            if ((Castling & WQ) != 0) sb.Append('Q');
            if ((Castling & BK) != 0) sb.Append('k');
            if ((Castling & BQ) != 0) sb.Append('q');
        }
        sb.Append(' ');
        sb.Append(EnPassant >= 0 ? $"{(char)('a' + EnPassant % 8)}{1 + EnPassant / 8}" : "-");
        sb.Append(' ').Append(HalfMove).Append(' ').Append(FullMove);
        return sb.ToString();
    }

    // ------------------------------------------------------------ ataque
    public bool IsAttacked(int sq, bool byWhite)
    {
        int r = sq / 8, f = sq % 8;
        bool Mine(int s, int piece) => Squares[s] == (byWhite ? 0 : 8) + piece;
        // peoes
        int pd = byWhite ? -1 : 1;
        for (int df = -1; df <= 1; df += 2)
        {
            int pf = f + df, pr = r + pd;
            if (pf >= 0 && pf < 8 && pr >= 0 && pr < 8 && Mine(pr * 8 + pf, Pawn)) return true;
        }
        // cavalos
        int[,] kn = { { 1, 2 }, { 2, 1 }, { 2, -1 }, { 1, -2 }, { -1, -2 }, { -2, -1 }, { -2, 1 }, { -1, 2 } };
        for (int i = 0; i < 8; i++)
        {
            int nf = f + kn[i, 0], nr = r + kn[i, 1];
            if (nf >= 0 && nf < 8 && nr >= 0 && nr < 8 && Mine(nr * 8 + nf, Knight)) return true;
        }
        // diagonais (bispo / dama)
        int[,] diag = { { 1, 1 }, { 1, -1 }, { -1, 1 }, { -1, -1 } };
        for (int i = 0; i < 4; i++)
        {
            int nf = f + diag[i, 0], nr = r + diag[i, 1];
            while (nf >= 0 && nf < 8 && nr >= 0 && nr < 8)
            {
                int p = Squares[nr * 8 + nf];
                if (p >= 0)
                {
                    if ((p & 8) == (byWhite ? 0 : 8) && ((p & 7) == Bishop || (p & 7) == Queen)) return true;
                    break;
                }
                nf += diag[i, 0]; nr += diag[i, 1];
            }
        }
        // linhas (torre / dama)
        int[,] orth = { { 1, 0 }, { -1, 0 }, { 0, 1 }, { 0, -1 } };
        for (int i = 0; i < 4; i++)
        {
            int nf = f + orth[i, 0], nr = r + orth[i, 1];
            while (nf >= 0 && nf < 8 && nr >= 0 && nr < 8)
            {
                int p = Squares[nr * 8 + nf];
                if (p >= 0)
                {
                    if ((p & 8) == (byWhite ? 0 : 8) && ((p & 7) == Rook || (p & 7) == Queen)) return true;
                    break;
                }
                nf += orth[i, 0]; nr += orth[i, 1];
            }
        }
        // rei
        for (int df = -1; df <= 1; df++)
            for (int dr = -1; dr <= 1; dr++)
            {
                if (df == 0 && dr == 0) continue;
                int kf = f + df, kr = r + dr;
                if (kf >= 0 && kf < 8 && kr >= 0 && kr < 8 && Mine(kr * 8 + kf, King)) return true;
            }
        return false;
    }

    public int KingSquare(bool white)
    {
        int want = (white ? 0 : 8) + King;
        for (int i = 0; i < 64; i++) if (Squares[i] == want) return i;
        return -1;
    }

    public bool InCheck(bool white) => IsAttacked(KingSquare(white), !white);

    // ------------------------------------------------------------ lances
    private static string SqName(int sq) => $"{(char)('a' + sq % 8)}{1 + sq / 8}";

    /// <summary>Lances legais em UCI ("e2e4", "e7e8q").</summary>
    public List<string> LegalMoves()
    {
        var result = new List<string>();
        bool me = WhiteToMove;
        for (int from = 0; from < 64; from++)
        {
            int p = Squares[from];
            if (p < 0 || ((p & 8) == 0) != me) continue;
            int piece = p & 7;
            int r = from / 8, f = from % 8;

            void Try(int to, int promo = -1)
            {
                int target = Squares[to];
                if (target >= 0 && ((target & 8) == 0) == me) return;
                if ((target & 7) == King && target >= 0) return; // capturar rei nunca e legal
                var b = ApplyRaw(from, to, promo);
                if (!b.InCheck(me)) result.Add(SqName(from) + SqName(to) + (promo >= 0 ? "nbrq"[promo].ToString() : ""));
            }

            if (piece == Pawn)
            {
                int dir = me ? 1 : -1;
                int startRank = me ? 1 : 6;
                int promoRank = me ? 7 : 0;
                void Push(int to)
                {
                    if (to / 8 == promoRank) { for (int pr = 0; pr < 4; pr++) Try(to, pr); }
                    else Try(to);
                }
                int nr = r + dir;
                if (nr >= 0 && nr < 8 && Squares[nr * 8 + f] < 0)
                {
                    Push(nr * 8 + f);
                    if (r == startRank && Squares[(r + 2 * dir) * 8 + f] < 0) Try((r + 2 * dir) * 8 + f);
                }
                for (int df = -1; df <= 1; df += 2)
                {
                    int nf = f + df;
                    if (nf < 0 || nf > 7 || nr < 0 || nr > 7) continue;
                    int to = nr * 8 + nf;
                    int tp = Squares[to];
                    if (tp >= 0 && ((tp & 8) == 0) != me) Push(to);
                    else if (tp < 0 && to == EnPassant) Try(to);
                }
            }
            else if (piece == Knight)
            {
                int[,] kn = { { 1, 2 }, { 2, 1 }, { 2, -1 }, { 1, -2 }, { -1, -2 }, { -2, -1 }, { -2, 1 }, { -1, 2 } };
                for (int i = 0; i < 8; i++)
                {
                    int nf = f + kn[i, 0], nr = r + kn[i, 1];
                    if (nf >= 0 && nf < 8 && nr >= 0 && nr < 8) Try(nr * 8 + nf);
                }
            }
            else if (piece == King)
            {
                for (int df = -1; df <= 1; df++)
                    for (int dr = -1; dr <= 1; dr++)
                    {
                        if (df == 0 && dr == 0) continue;
                        int nf = f + df, nr = r + dr;
                        if (nf >= 0 && nf < 8 && nr >= 0 && nr < 8) Try(nr * 8 + nf);
                    }
                int home = me ? 4 : 60;
                if (from == home && !InCheck(me))
                {

                    int kingSide = me ? WK : BK, queenSide = me ? WQ : BQ;
                    if ((Castling & kingSide) != 0 && Squares[home + 1] < 0 && Squares[home + 2] < 0
                        && !IsAttacked(home + 1, !me) && !IsAttacked(home + 2, !me))
                        Try(home + 2);
                    if ((Castling & queenSide) != 0 && Squares[home - 1] < 0 && Squares[home - 2] < 0 && Squares[home - 3] < 0
                        && !IsAttacked(home - 1, !me) && !IsAttacked(home - 2, !me))
                        Try(home - 2);
                }
            }
            else
            {
                int[,] dirs;
                if (piece == Bishop) dirs = new[,] { { 1, 1 }, { 1, -1 }, { -1, 1 }, { -1, -1 } };
                else if (piece == Rook) dirs = new[,] { { 1, 0 }, { -1, 0 }, { 0, 1 }, { 0, -1 } };
                else dirs = new[,] { { 1, 1 }, { 1, -1 }, { -1, 1 }, { -1, -1 }, { 1, 0 }, { -1, 0 }, { 0, 1 }, { 0, -1 } };
                for (int i = 0; i < dirs.GetLength(0); i++)
                {
                    int nf = f + dirs[i, 0], nr = r + dirs[i, 1];
                    while (nf >= 0 && nf < 8 && nr >= 0 && nr < 8)
                    {
                        int to = nr * 8 + nf;
                        int target = Squares[to];
                        if (target < 0) Try(to);
                        else
                        {
                            if (((target & 8) == 0) != me && (target & 7) != King) Try(to);
                            break;
                        }
                        nf += dirs[i, 0]; nr += dirs[i, 1];
                    }
                }
            }
        }
        return result;
    }

    private Board ApplyRaw(int from, int to, int promo)
    {
        var b = Clone();
        b.ApplyOnThis(from, to, promo);
        return b;
    }

    private void ApplyOnThis(int from, int to, int promo)
    {
        int p = Squares[from];
        int piece = p & 7;
        int color = p & 8;
        bool white = color == 0;
        int prevCastling = Castling;
        int prevEp = EnPassant;
        int captured = Squares[to];
        _history.Add((from, to, promo, prevCastling, prevEp));

        Squares[from] = -1;
        // en passant
        if (piece == Pawn && to == EnPassant && captured < 0)
        {
            int capSq = white ? to - 8 : to + 8;
            Squares[capSq] = -1;
            captured = 0;
        }
        Squares[to] = promo >= 0 ? color + promo : p;
        // roque: move a torre
        if (piece == King && Math.Abs((to % 8) - (from % 8)) == 2)
        {
            if (to > from) { Squares[to - 1] = Squares[to + 1]; Squares[to + 1] = -1; }
            else { Squares[to + 1] = Squares[to - 2]; Squares[to - 2] = -1; }
        }
        // direitos de roque
        if (piece == King) Castling &= ~(white ? (WK | WQ) : (BK | BQ));
        if (from == 0 || to == 0) Castling &= ~WQ;
        if (from == 7 || to == 7) Castling &= ~WK;
        if (from == 56 || to == 56) Castling &= ~BQ;
        if (from == 63 || to == 63) Castling &= ~BK;

        EnPassant = -1;
        if (piece == Pawn && Math.Abs(to - from) == 16) EnPassant = (from + to) / 2;
        HalfMove = (piece == Pawn || captured >= 0) ? 0 : HalfMove + 1;
        if (!white) FullMove++;
        WhiteToMove = !WhiteToMove;
        _repetitionKeys.Add(ZobristHash());
    }

    /// <summary>Aplica um lance UCI; retorna false se ilegal.</summary>
    public bool Push(string uci)
    {
        uci = uci.Trim().ToLowerInvariant();
        if (uci.Length < 4) return false;
        foreach (var legal in LegalMoves())
        {
            if (legal != uci && !(legal.Length == 4 && uci.Length == 5 && legal == uci[..4] && uci[4] == 'q')) continue;
            string l = legal;
            int from = (l[0] - 'a') + (l[1] - '1') * 8;
            int to = (l[2] - 'a') + (l[3] - '1') * 8;
            int promo = l.Length == 5 ? "nbrq".IndexOf(l[4]) : -1;
            ApplyOnThis(from, to, promo);
            return true;
        }
        return false;
    }

    // ------------------------------------------------------------ estado
    public bool IsCheckmate() => InCheck(WhiteToMove) && LegalMoves().Count == 0;
    public bool IsStalemate() => !InCheck(WhiteToMove) && LegalMoves().Count == 0;

    public bool IsInsufficientMaterial()
    {
        int knights = 0, bishops = 0, others = 0;
        for (int i = 0; i < 64; i++)
        {
            int p = Squares[i];
            if (p < 0) continue;
            int piece = p & 7;
            if (piece == Pawn || piece == Rook || piece == Queen) others++;
            else if (piece == Knight) knights++;
            else if (piece == Bishop) bishops++;
            else if (piece == King) { }
        }
        return others == 0 && knights + bishops <= 1;
    }

    public bool IsThreefold() => _repetitionKeys.FindAll(k => k == _repetitionKeys[^1]).Count >= 3;
    public bool IsFiftyMove() => HalfMove >= 100;

    public bool IsDraw() => IsStalemate() || IsInsufficientMaterial() || IsThreefold() || IsFiftyMove();
    public bool IsGameOver() => IsCheckmate() || IsDraw();

    /// <summary>Resultado apos reivindicacao automatica: 1 brancas, 0 pretas, 0.5 empate, null em andamento.</summary>
    public double? Outcome()
    {
        if (IsCheckmate()) return WhiteToMove ? 0.0 : 1.0;
        if (IsDraw()) return 0.5;
        return null;
    }

    public int ZobristHash()
    {
        ulong h = 0x9E3779B97F4A7C15UL;
        for (int i = 0; i < 64; i++)
        {
            int p = Squares[i];
            if (p < 0) continue;
            h ^= (ulong)(p + 1) * (0xBF58476D1CE4E5B9UL + (ulong)i * 0x94D049BB133111EBUL);
        }
        h ^= (ulong)(WhiteToMove ? 1 : 2);
        h ^= (ulong)Castling * 0x100000001B3UL;
        h ^= (ulong)(EnPassant + 1) * 0x9E3779B1UL;
        h ^= h >> 33; h *= 0xFF51AFD7ED558CCDUL; h ^= h >> 33;
        return (int)(h & 0x7FFFFFFF);
    }
}
