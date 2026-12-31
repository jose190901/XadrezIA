using System;
using System.Collections.Generic;
using System.IO;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace XadrezIA.Core;

/// <summary>
/// Modelo linear de avaliacao (porte fiel do modelo Python de project/engine/model.py).
/// O JSON e compativel com memory/model.json: mesmos campos e mesma ordem de pesos.
/// </summary>
public sealed class EvaluationModel
{
    public static readonly double[] DefaultWeights = { 30, -15, -12, 40, 10, -25, 12, 20, 35, 18, 10, 12 };
    public static readonly double[] FeatureScale = { 40, 20, 15, 40, 15, 25, 1, 12, 20, 20, 15, 20 };
    public static readonly int[] PieceValues = { 100, 300, 320, 500, 900, 0 }; // P N B R Q K
    public static readonly int[] LevelThresholds = { 15, 60, 150, 400, 900, 2000, 4000 };
    public const double Mate = 100000.0;

    public double[] Weights { get; set; } = (double[])DefaultWeights.Clone();
    public double Bias { get; set; }
    public double LearningRate { get; set; } = 0.02;
    public int Updates { get; set; }
    public int GamesPlayed { get; set; }
    public int Wins { get; set; }
    public int Losses { get; set; }
    public int Draws { get; set; }
    public double CreatedAt { get; set; } = NowUnix();
    public double SavedAt { get; set; }

    public string? Path { get; private set; }

    public static double NowUnix() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() / 1000.0;

    // ------------------------------------------------------------------ IO
    public static EvaluationModel Load(string path)
    {
        var m = new EvaluationModel { Path = path };
        if (!File.Exists(path)) return m;
        try
        {
            using var doc = JsonDocument.Parse(File.ReadAllText(path));
            var r = doc.RootElement;
            if (r.TryGetProperty("weights", out var w) && w.ValueKind == JsonValueKind.Array && w.GetArrayLength() == 12)
                for (int i = 0; i < 12; i++) m.Weights[i] = w[i].GetDouble();
            if (r.TryGetProperty("bias", out var bias)) m.Bias = bias.GetDouble();
            if (r.TryGetProperty("learning_rate", out var lr)) m.LearningRate = lr.GetDouble();
            if (r.TryGetProperty("updates", out var up)) m.Updates = up.GetInt32();
            if (r.TryGetProperty("games_played", out var gp)) m.GamesPlayed = gp.GetInt32();
            if (r.TryGetProperty("wins", out var wi)) m.Wins = wi.GetInt32();
            if (r.TryGetProperty("losses", out var lo)) m.Losses = lo.GetInt32();
            if (r.TryGetProperty("draws", out var dr)) m.Draws = dr.GetInt32();
            if (r.TryGetProperty("created_at", out var ca)) m.CreatedAt = ca.GetDouble();
        }
        catch (Exception)
        {
            // arquivo corrompido: mantem os padroes
        }
        return m;
    }

    private static readonly JsonSerializerOptions JsonOpts = new()
    {
        WriteIndented = true,
        DefaultIgnoreCondition = JsonIgnoreCondition.Never,
    };

    public void Save(string? path = null)
    {
        var target = path ?? Path;
        if (string.IsNullOrEmpty(target)) return;
        var dir = System.IO.Path.GetDirectoryName(target);
        if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
        SavedAt = NowUnix();
        var rounded = new double[12];
        for (int i = 0; i < 12; i++) rounded[i] = Math.Round(Weights[i], 4);
        var payload = new Dictionary<string, object>
        {
            ["weights"] = rounded,
            ["bias"] = Math.Round(Bias, 4),
            ["learning_rate"] = LearningRate,
            ["updates"] = Updates,
            ["games_played"] = GamesPlayed,
            ["wins"] = Wins,
            ["losses"] = Losses,
            ["draws"] = Draws,
            ["created_at"] = CreatedAt,
            ["saved_at"] = SavedAt,
        };
        var tmp = target + ".tmp";
        File.WriteAllText(tmp, JsonSerializer.Serialize(payload, JsonOpts));
        File.Move(tmp, target, overwrite: true);
    }

    // -------------------------------------------------------------- nivel
    public int Level()
    {
        int lvl = 1;
        for (int i = 0; i < LevelThresholds.Length; i++)
            if (Updates >= LevelThresholds[i]) lvl = i + 2;
        return lvl;
    }

    public double LevelProgress()
    {
        int lvl = Level();
        int cur = lvl >= 2 ? LevelThresholds[lvl - 2] : 0;
        if (lvl - 1 >= LevelThresholds.Length) return 1.0;
        int nxt = LevelThresholds[lvl - 1];
        return Math.Clamp((Updates - cur) / (double)(nxt - cur), 0.0, 1.0);
    }

    // -------------------------------------------------------------- avaliacao
    public static int Material(Board b, bool white)
    {
        int total = 0;
        for (int sq = 0; sq < 64; sq++)
        {
            int p = b.Squares[sq];
            if (p < 0) continue;
            bool isWhite = (p & 8) == 0;
            if (isWhite == white) total += PieceValues[p & 7];
        }
        return total;
    }

    public double Evaluate(Board b)
    {
        if (b.IsCheckmate()) return -Mate;
        if (b.IsStalemate() || b.IsInsufficientMaterial()) return 0.0;
        double[] feats = Features.Extract(b);
        double pos = 0;
        for (int i = 0; i < 12; i++) pos += Weights[i] * feats[i] * FeatureScale[i];
        double phase = Features.PhaseFactor(b);
        pos *= 0.85 + 0.15 * phase;
        int mat = Material(b, b.WhiteToMove) - Material(b, !b.WhiteToMove);
        return mat + pos + Bias * 100.0 + 5.0;
    }

    public double EvaluateWhite(Board b)
    {
        double s = Evaluate(b);
        return b.WhiteToMove ? s : -s;
    }

    public double EvaluateNormWhite(Board b)
    {
        if (b.IsCheckmate()) return b.WhiteToMove ? 0.0 : 1.0;
        if (b.IsStalemate() || b.IsInsufficientMaterial()) return 0.5;
        double v = EvaluateWhite(b) / 1000.0;
        return 0.5 + 0.5 * Math.Clamp(v, -1.0, 1.0);
    }

    public void Learn(Board b, double target, double? lr = null)
    {
        double rate = lr ?? LearningRate;
        double[] feats = Features.Extract(b);
        double pred = Evaluate(b);
        double err = target - pred;
        double errU = Math.Clamp(err / 1000.0, -1.0, 1.0);
        for (int i = 0; i < 12; i++)
        {
            double delta = rate * errU * feats[i] * FeatureScale[i] * 0.02;
            Weights[i] = Math.Clamp(Weights[i] + delta, -250.0, 250.0);
        }
        Bias = Math.Clamp(Bias + rate * errU * 0.02, -2.0, 2.0);
        Updates++;
    }

    public void RecordResult(double resultForEngine)
    {
        GamesPlayed++;
        if (resultForEngine >= 0.75) Wins++;
        else if (resultForEngine <= 0.25) Losses++;
        else Draws++;
    }

    public string Summary() =>
        $"nivel {Level()} (updates={Updates}, jogos={GamesPlayed}, V={Wins}/E={Draws}/D={Losses})";
}
