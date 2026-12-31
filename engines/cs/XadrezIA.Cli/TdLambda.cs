using System;
using System.Collections.Generic;

namespace XadrezIA.Core;

/// <summary>Treinamento TD(lambda) sobre posicoes de partidas (porte de learning.py).</summary>
public static class TdLambda
{
    public const double Lambda = 0.9;
    public const double TargetScale = 1000.0;

    private static double? TerminalWhite(Board b)
    {
        if (b.IsCheckmate()) return b.WhiteToMove ? 0.0 : 1.0;
        if (b.IsStalemate() || b.IsInsufficientMaterial() || b.IsThreefold()) return 0.5;
        return null;
    }

    public static (int updates, double maxDelta) TrainOnGame(EvaluationModel model, IReadOnlyList<Board> positions, double resultWhite, double? lr = null)
    {
        int n = positions.Count;
        if (n == 0) return (0, 0);
        var targets = new double[n];
        Board last = positions[n - 1];
        double? term = TerminalWhite(last);
        double finalWhite = term ?? resultWhite;
        targets[n - 1] = last.WhiteToMove ? finalWhite : 1.0 - finalWhite;
        for (int i = n - 2; i >= 0; i--)
        {
            Board board = positions[i];
            Board next = positions[i + 1];
            double vNextWhite = model.EvaluateNormWhite(next);
            double vNext = board.WhiteToMove ? vNextWhite : 1.0 - vNextWhite;
            vNext = Math.Clamp(vNext, 0.0, 1.0);
            targets[i] = (1.0 - Lambda) * vNext + Lambda * targets[i + 1];
        }
        double maxDelta = 0;
        for (int i = 0; i < n; i++)
        {
            double[] before = (double[])model.Weights.Clone();
            model.Learn(positions[i], targets[i] * TargetScale, lr);
            for (int j = 0; j < 12; j++) maxDelta = Math.Max(maxDelta, Math.Abs(model.Weights[j] - before[j]));
        }
        return (n, maxDelta);
    }

    public static double BlendResult(double resultWhite, bool engineWhite) => engineWhite ? resultWhite : 1.0 - resultWhite;
}
