using System;

namespace XadrezIA.Core;

/// <summary>12 caracteristicas posicionais (porte de project/engine/features.py).</summary>
public static class Features
{
    private static readonly int[,] KnightMoves = { { 1, 2 }, { 2, 1 }, { 2, -1 }, { 1, -2 }, { -1, -2 }, { -2, -1 }, { -2, 1 }, { -1, 2 } };
    private static readonly int[,] Diag = { { 1, 1 }, { 1, -1 }, { -1, 1 }, { -1, -1 } };
    private static readonly int[,] Orth = { { 1, 0 }, { -1, 0 }, { 0, 1 }, { 0, -1 } };

    private static bool Own(int p, bool white) => p >= 0 && ((p & 8) == 0) == white;
    private static int Type(int p) => p & 7;

    private static int PieceCount(Board b)
    {
        int n = 0;
        for (int i = 0; i < 64; i++) if (b.Squares[i] >= 0) n++;
        return n;
    }

    private static int PawnCount(Board b)
    {
        int n = 0;
        for (int i = 0; i < 64; i++) if (b.Squares[i] >= 0 && Type(b.Squares[i]) == Board.Pawn) n++;
        return n;
    }

    private static (double structured, double isolated, double doubled, double passed, double advanced) PawnProfile(Board b, bool white)
    {
        var files = new int[8];
        var oppFiles = new int[8];
        var pawns = new System.Collections.Generic.List<(int F, int R)>();
        for (int sq = 0; sq < 64; sq++)
        {
            int p = b.Squares[sq];
            if (p < 0 || Type(p) != Board.Pawn) continue;
            int f = sq % 8, r = sq / 8;
            if (Own(p, white)) { files[f]++; pawns.Add((f, r)); }
            else oppFiles[f]++;
        }
        int n = pawns.Count;
        if (n == 0) return (0, 0, 0, 0, 0);
        int isolated = 0, doubled = 0, passed = 0;
        double advanced = 0;
        foreach (var (f, r) in pawns)
        {
            if (files[f] >= 2) doubled++;
            if (!((f > 0 && files[f - 1] > 0) || (f < 7 && files[f + 1] > 0))) isolated++;
            double rel = white ? r - 1 : 6 - r;
            bool isPassed = true;
            for (int df = -1; df <= 1 && isPassed; df++)
            {
                int nf = f + df;
                if (nf < 0 || nf > 7 || oppFiles[nf] == 0) continue;
                // existe peao adversario na coluna nf: verifica se algum esta a frente (rank relativo maior)
                for (int osq = 0; osq < 64; osq++)
                {
                    int op = b.Squares[osq];
                    if (op < 0 || Type(op) != Board.Pawn || Own(op, white) || osq % 8 != nf) continue;
                    double orel = white ? osq / 8 - 1 : 6 - osq / 8;
                    if (orel > rel) { isPassed = false; break; }
                }
            }
            if (isPassed) passed++;
            advanced += white ? 7 - r : r;
        }
        double structured = (n - doubled) / (double)n * (n == 1 ? 0.5 : 1.0);
        return (structured, isolated, doubled, passed, advanced);
    }

    private static (double shield, double central) KingTerms(Board b, bool white)
    {
        int ks = b.KingSquare(white);
        if (ks < 0) return (0, 0);
        int f = ks % 8, r = ks / 8, home = white ? 0 : 7;
        double central = (f >= 3 && f <= 4 && Math.Abs(r - home) <= 1) ? 1.0 : 0.0;
        double shield = 0;
        for (int df = -1; df <= 1; df++)
        {
            int nf = f + df;
            if (nf < 0 || nf > 7) continue;
            for (int dr = 1; dr <= 2; dr++)
            {
                int nr = white ? r + dr : r - dr;
                if (nr < 0 || nr > 7) continue;
                int p = b.Squares[nr * 8 + nf];
                if (Own(p, white) && Type(p) == Board.Pawn) { shield += 1; break; }
            }
        }
        if ((f == 1 || f == 2 || f == 5 || f == 6) && Math.Abs(r - home) <= 1) shield += 0.5;
        return (shield, central);
    }

    /// <summary>Casas atacadas pela peca em `sq` (sem considerar a propria ocupacao), estilo python-chess attacks_mask.</summary>
    public static ulong AttacksMask(Board b, int sq)
    {
        int p = b.Squares[sq];
        if (p < 0) return 0;
        int piece = Type(p);
        int f = sq % 8, r = sq / 8;
        ulong mask = 0;
        void Set(int nf, int nr) { if (nf >= 0 && nf < 8 && nr >= 0 && nr < 8) mask |= 1UL << (nr * 8 + nf); }
        if (piece == Board.Knight)
        {
            for (int i = 0; i < 8; i++) Set(f + KnightMoves[i, 0], r + KnightMoves[i, 1]);
        }
        else if (piece == Board.King)
        {
            for (int df = -1; df <= 1; df++)
                for (int dr = -1; dr <= 1; dr++)
                    if (df != 0 || dr != 0) Set(f + df, r + dr);
        }
        else
        {
            bool diag = piece == Board.Bishop || piece == Board.Queen;
            bool orth = piece == Board.Rook || piece == Board.Queen;
            if (diag)
                for (int i = 0; i < 4; i++) Ray(b, f, r, Diag[i, 0], Diag[i, 1], ref mask);
            if (orth)
                for (int i = 0; i < 4; i++) Ray(b, f, r, Orth[i, 0], Orth[i, 1], ref mask);
        }
        return mask;
    }

    private static void Ray(Board b, int f, int r, int df, int dr, ref ulong mask)
    {
        int nf = f + df, nr = r + dr;
        while (nf >= 0 && nf < 8 && nr >= 0 && nr < 8)
        {
            int to = nr * 8 + nf;
            mask |= 1UL << to;
            if (b.Squares[to] >= 0) break;
            nf += df; nr += dr;
        }
    }

    private static int Mobility(Board b, bool white)
    {
        ulong own = 0;
        for (int i = 0; i < 64; i++) if (Own(b.Squares[i], white)) own |= 1UL << i;
        int total = 0;
        for (int sq = 0; sq < 64; sq++)
        {
            int p = b.Squares[sq];
            if (!Own(p, white)) continue;
            int piece = Type(p);
            if (piece == Board.Knight || piece == Board.Bishop || piece == Board.Rook || piece == Board.Queen)
                total += System.Numerics.BitOperations.PopCount(AttacksMask(b, sq) & ~own);
        }
        return total;
    }

    private static double Center(Board b, bool white)
    {
        double c = 0;
        foreach (int sq in new[] { 27, 28, 35, 36 }) // d4 e4 d5 e5
        {
            int p = b.Squares[sq];
            if (Own(p, white) && Type(p) == Board.Pawn) c += 1.0;
        }
        return c;
    }

    private static double Developed(Board b, bool white)
    {
        int homeRank = white ? 0 : 7;
        double c = 0;
        for (int sq = 0; sq < 64; sq++)
        {
            int p = b.Squares[sq];
            if (!Own(p, white)) continue;
            int piece = Type(p);
            if ((piece == Board.Knight || piece == Board.Bishop) && sq / 8 != homeRank) c++;
        }
        return c;
    }

    private static double RooksOpen(Board b, bool white)
    {
        var ownFiles = new int[8];
        var allFiles = new int[8];
        for (int sq = 0; sq < 64; sq++)
        {
            int p = b.Squares[sq];
            if (p < 0 || Type(p) != Board.Pawn) continue;
            allFiles[sq % 8]++;
            if (Own(p, white)) ownFiles[sq % 8]++;
        }
        double count = 0;
        for (int sq = 0; sq < 64; sq++)
        {
            int p = b.Squares[sq];
            if (!Own(p, white) || Type(p) != Board.Rook) continue;
            int f = sq % 8;
            if (allFiles[f] == 0) count += 1.0;
            else if (ownFiles[f] == 0) count += 0.5;
        }
        return count;
    }

    private static double BishopPair(Board b, bool white)
    {
        int c = 0;
        for (int sq = 0; sq < 64; sq++)
        {
            int p = b.Squares[sq];
            if (Own(p, white) && Type(p) == Board.Bishop) c++;
        }
        return c >= 2 ? 1.0 : 0.0;
    }

    public static double[] SideTerms(Board b, bool white)
    {
        var (s, iso, dbl, passed, adv) = PawnProfile(b, white);
        var (ks, kc) = KingTerms(b, white);
        return new[]
        {
            s,
            -iso,
            -dbl,
            passed,
            ks,
            -kc,
            Mobility(b, white) / 10.0,
            RooksOpen(b, white),
            BishopPair(b, white),
            Center(b, white),
            Developed(b, white) / 4.0,
            adv / 8.0,
        };
    }

    public static double[] Extract(Board b)
    {
        double[] w = SideTerms(b, true);
        double[] bl = SideTerms(b, false);
        var diff = new double[12];
        for (int i = 0; i < 12; i++) diff[i] = w[i] - bl[i];
        if (!b.WhiteToMove) for (int i = 0; i < 12; i++) diff[i] = -diff[i];
        return diff;
    }

    public static double PhaseFactor(Board b) => Math.Min(1.0, (PieceCount(b) - PawnCount(b)) / 20.0);
}
