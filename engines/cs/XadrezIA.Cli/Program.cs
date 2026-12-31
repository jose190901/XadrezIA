using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text.Json;

namespace XadrezIA.Core;

/// <summary>
/// CLI do motor C# do Xadrez IA. Compativel com memory/model.json.
///   xadrezia status
///   xadrezia eval "fen"
///   xadrezia moves "fen"
///   xadrezia perft [profundidade] [fen]
///   xadrezia search "fen" [profundidade]
///   xadrezia learn partida.json            ({"moves":[...],"result_white":1.0,"engine_white":false})
///   xadrezia selfplay [jogos]
/// </summary>
public static class Program
{
    public static int Main(string[] args)
    {
        string cmd = args.Length > 0 ? args[0] : "help";
        string modelPath = Environment.GetEnvironmentVariable("XADREZIA_MODEL") ?? DefaultModelPath();
        switch (cmd)
        {
            case "status": return Status(modelPath);
            case "eval": return Eval(modelPath, Arg(args, 1, Board.StartFen));
            case "moves": return Moves(Arg(args, 1, Board.StartFen));
            case "perft": return Perft(args);
            case "search": return SearchCmd(modelPath, Arg(args, 1, Board.StartFen), int.TryParse(Arg(args, 2, "2"), out var d) ? d : 2);
            case "learn": return LearnCmd(modelPath, Arg(args, 1, ""));
            case "selfplay": return SelfPlay(modelPath, int.TryParse(Arg(args, 1, "1"), out var g) ? g : 1);
            default:
                Console.WriteLine("XadrezIA C# (motor compativel com memory/model.json)");
                Console.WriteLine("Comandos: status | eval [fen] | moves [fen] | perft [prof] [fen] | search [fen] [prof] | learn partida.json | selfplay [jogos]");
                return 0;
        }
    }

    private static string Arg(string[] a, int i, string fallback) => i < a.Length && a[i] != "-" ? a[i] : fallback;

    private static string DefaultModelPath() => Path.Combine(FindRoot(), "memory", "model.json");

    private static string FindRoot()
    {
        var dir = new DirectoryInfo(AppContext.BaseDirectory);
        while (dir != null)
        {
            if (Directory.Exists(Path.Combine(dir.FullName, "project")) && Directory.Exists(Path.Combine(dir.FullName, "engines")))
                return dir.FullName;
            dir = dir.Parent;
        }
        return AppContext.BaseDirectory;
    }

    private static int Status(string modelPath)
    {
        var m = EvaluationModel.Load(modelPath);
        Console.WriteLine($"modelo: {modelPath}");
        Console.WriteLine(m.Summary());
        Console.WriteLine($"progresso: {m.LevelProgress() * 100:0.0}%  bias: {m.Bias:0.000}  lr: {m.LearningRate}");
        Console.WriteLine("pesos: " + string.Join(", ", m.Weights.Select(w => w.ToString("0.##"))));
        return 0;
    }

    private static int Eval(string modelPath, string fen)
    {
        var m = EvaluationModel.Load(modelPath);
        var b = new Board(fen);
        Console.WriteLine(JsonSerializer.Serialize(new
        {
            score = Math.Round(m.Evaluate(b), 2),
            white = Math.Round(m.EvaluateWhite(b), 2),
            normWhite = Math.Round(m.EvaluateNormWhite(b), 4),
            fen = b.ToFen(),
        }));
        return 0;
    }

    private static int Moves(string fen)
    {
        var b = new Board(fen);
        Console.WriteLine(string.Join(" ", b.LegalMoves()));
        return 0;
    }

    /// <summary>Perft proprio do tabuleiro C# (independente do Rust) para validacao.</summary>
    private static long PerftCount(string fen, int depth)
    {
        var b = new Board(fen);
        return Count(b, depth);
        long Count(Board board, int d)
        {
            if (d == 0) return 1;
            var moves = board.LegalMoves();
            if (d == 1) return moves.Count;
            long total = 0;
            foreach (var mv in moves)
            {
                var nb = board.Clone();
                nb.Push(mv);
                total += Count(nb, d - 1);
            }
            return total;
        }
    }

    private static int Perft(string[] args)
    {
        int depth = int.TryParse(Arg(args, 1, "3"), out var d) ? d : 3;
        string fen = Arg(args, 2, Board.StartFen);
        long n = PerftCount(fen, depth);
        Console.WriteLine($"perft({depth}) = {n}");
        return 0;
    }

    private static double SearchBest(Board b, EvaluationModel model, int depth, out string best)
    {
        var moves = b.LegalMoves();
        best = moves[0];
        double bestScore = double.NegativeInfinity;
        foreach (var mv in moves)
        {
            var nb = b.Clone();
            nb.Push(mv);
            double s = -Negamax(nb, model, depth - 1, -1e9, 1e9);
            if (s > bestScore) { bestScore = s; best = mv; }
        }
        return bestScore;
    }

    private static double Negamax(Board b, EvaluationModel model, int depth, double alpha, double beta)
    {
        var moves = b.LegalMoves();
        if (moves.Count == 0) return b.InCheck(b.WhiteToMove) ? -EvaluationModel.Mate : 0.0;
        if (depth <= 0) return model.Evaluate(b);
        double best = double.NegativeInfinity;
        foreach (var mv in moves)
        {
            var nb = b.Clone();
            nb.Push(mv);
            double s = -Negamax(nb, model, depth - 1, -beta, -alpha);
            if (s > best) best = s;
            if (best > alpha) alpha = best;
            if (alpha >= beta) break;
        }
        return best;
    }

    private static int SearchCmd(string modelPath, string fen, int depth)
    {
        var model = EvaluationModel.Load(modelPath);
        var b = new Board(fen);
        double score = SearchBest(b, model, Math.Clamp(depth, 1, 4), out var best);
        Console.WriteLine(JsonSerializer.Serialize(new { move = best, score = Math.Round(score, 1), depth, engine = "csharp", level = model.Level() }));
        return 0;
    }

    private static int LearnCmd(string modelPath, string file)
    {
        if (!File.Exists(file)) { Console.Error.WriteLine("erro: informe o arquivo da partida"); return 1; }
        using var doc = JsonDocument.Parse(File.ReadAllText(file));
        var root = doc.RootElement;
        var b = new Board();
        var positions = new List<Board> { b.Clone() };
        foreach (var el in root.GetProperty("moves").EnumerateArray())
        {
            if (!b.Push(el.GetString() ?? "")) break;
            positions.Add(b.Clone());
        }
        if (b.Outcome() == null) { Console.Error.WriteLine("erro: partida sem resultado"); return 1; }
        double resultWhite = root.TryGetProperty("result_white", out var rw) ? rw.GetDouble() : b.Outcome()!.Value;
        bool engineWhite = root.TryGetProperty("engine_white", out var ew) && ew.GetBoolean();
        var model = EvaluationModel.Load(modelPath);
        var (updates, maxDelta) = TdLambda.TrainOnGame(model, positions, resultWhite);
        model.RecordResult(TdLambda.BlendResult(resultWhite, engineWhite));
        model.Save();
        Console.WriteLine(JsonSerializer.Serialize(new { updates, maxDelta = Math.Round(maxDelta, 4), level = model.Level(), gamesPlayed = model.GamesPlayed }));
        return 0;
    }

    private static int SelfPlay(string modelPath, int games)
    {
        var model = EvaluationModel.Load(modelPath);
        int engineWins = 0, other = 0;
        for (int g = 0; g < games; g++)
        {
            var b = new Board();
            var positions = new List<Board> { b.Clone() };
            double result = 0.5;
            for (int ply = 0; ply < 160; ply++)
            {
                var moves = b.LegalMoves();
                if (moves.Count == 0) { result = b.InCheck(b.WhiteToMove) ? (b.WhiteToMove ? 0.0 : 1.0) : 0.5; break; }
                // lado engine (pretas) joga busca; brancas jogam quase-aleatorio para gerar variedade
                string mv;
                if (!b.WhiteToMove)
                {
                    // Engine joga a cada lance; a busca rasa mantem o self-play rapido.
                    SearchBest(b, model, 1, out mv);
                }
                else
                {
                    mv = moves[Random.Shared.Next(moves.Count)];
                }
                b.Push(mv);
                positions.Add(b.Clone());
                if (b.IsGameOver()) { result = b.Outcome() ?? 0.5; break; }
            }
            var (updates, _) = TdLambda.TrainOnGame(model, positions, result);
            model.RecordResult(TdLambda.BlendResult(result, false));
            model.Save();
            if (result == 0.0) engineWins++; else other++;
            Console.WriteLine($"jogo {g + 1}/{games}: resultado brancas={result} lances={positions.Count - 1} updates={updates} nivel={model.Level()}");
        }
        Console.WriteLine($"selfplay: engine(pretas) venceu {engineWins}/{games}");
        return 0;
    }
}
