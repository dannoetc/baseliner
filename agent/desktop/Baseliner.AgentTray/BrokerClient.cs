using System.Diagnostics;
using System.IO;
using System.IO.Pipes;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace Baseliner.AgentTray;

public sealed class BrokerClient
{
    private readonly RuntimeOptions _options;

    public BrokerClient(RuntimeOptions options)
    {
        _options = options;
    }

    public async Task<SnapshotData> GetSnapshotAsync(CancellationToken cancellationToken)
    {
        try
        {
            var brokerResult = await InvokeBrokerAsync("GetSnapshot", parameters: null, cancellationToken);
            return SnapshotData.FromJson(
                brokerResult.ToJsonString(new JsonSerializerOptions { WriteIndented = true }),
                "broker");
        }
        catch (Exception ex)
        {
            var localJson = await InvokeAgentJsonAsync(
                "tray-status",
                cancellationToken,
                extraArgs: Array.Empty<string>());
            var snapshot = SnapshotData.FromJson(localJson, "local fallback");
            return snapshot.WithFallbackNote(ex.Message);
        }
    }

    public async Task<string> CreateSupportBundleAsync(CancellationToken cancellationToken)
    {
        try
        {
            var brokerResult = await InvokeBrokerAsync(
                "CreateSupportBundle",
                new JsonObject
                {
                    ["since_hours"] = 24,
                    ["max_run_logs"] = 50,
                    ["include_queue"] = true,
                },
                cancellationToken);
            var path = brokerResult["path"]?.GetValue<string?>();
            if (string.IsNullOrWhiteSpace(path))
            {
                throw new InvalidOperationException("Broker response did not include support bundle path.");
            }

            return path;
        }
        catch
        {
            var output = await InvokeAgentCommandAsync(
                "support-bundle",
                cancellationToken,
                extraArgs: Array.Empty<string>());
            var path = output
                .Split(new[] { "\r\n", "\n" }, StringSplitOptions.RemoveEmptyEntries)
                .LastOrDefault();
            if (string.IsNullOrWhiteSpace(path))
            {
                throw new InvalidOperationException("Support bundle command returned no output path.");
            }

            return path;
        }
    }

    public string GetLogsDirectory() => Path.Combine(_options.StateDir, "logs");

    private async Task<JsonObject> InvokeBrokerAsync(
        string method,
        JsonObject? parameters,
        CancellationToken cancellationToken)
    {
        var request = new JsonObject
        {
            ["request_id"] = $"tray-{Guid.NewGuid():N}",
            ["method"] = method,
            ["params"] = parameters ?? new JsonObject(),
        };

        await using var pipe = new NamedPipeClientStream(
            ".",
            NormalizePipeName(_options.PipeName),
            PipeDirection.InOut,
            PipeOptions.Asynchronous);
        await pipe.ConnectAsync(2000, cancellationToken);

        await using var writer = new StreamWriter(pipe, new UTF8Encoding(false), 4096, leaveOpen: true);
        using var reader = new StreamReader(pipe, Encoding.UTF8, leaveOpen: true);

        await writer.WriteLineAsync(request.ToJsonString());
        await writer.FlushAsync();

        var responseLine = await reader.ReadLineAsync(cancellationToken);
        if (string.IsNullOrWhiteSpace(responseLine))
        {
            throw new InvalidOperationException("Broker returned an empty response.");
        }

        var response = JsonNode.Parse(responseLine) as JsonObject
            ?? throw new InvalidOperationException("Broker returned an invalid JSON payload.");
        if (response["ok"]?.GetValue<bool?>() != true)
        {
            var error = response["error"]?["message"]?.GetValue<string?>() ?? "broker request failed";
            throw new InvalidOperationException(error);
        }

        return response["result"] as JsonObject
            ?? throw new InvalidOperationException("Broker response did not contain a result object.");
    }

    private async Task<string> InvokeAgentJsonAsync(
        string command,
        CancellationToken cancellationToken,
        IReadOnlyList<string> extraArgs)
    {
        var output = await InvokeAgentCommandAsync(command, cancellationToken, extraArgs);
        JsonNode.Parse(output);
        return output;
    }

    private async Task<string> InvokeAgentCommandAsync(
        string command,
        CancellationToken cancellationToken,
        IReadOnlyList<string> extraArgs)
    {
        var exePath = ResolveAgentExePath();
        var startInfo = new ProcessStartInfo
        {
            FileName = exePath,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            UseShellExecute = false,
            CreateNoWindow = true,
        };
        startInfo.ArgumentList.Add("--config");
        startInfo.ArgumentList.Add(_options.ConfigPath);
        startInfo.ArgumentList.Add("--state-dir");
        startInfo.ArgumentList.Add(_options.StateDir);
        startInfo.ArgumentList.Add(command);
        foreach (var extraArg in extraArgs)
        {
            startInfo.ArgumentList.Add(extraArg);
        }

        using var process = Process.Start(startInfo)
            ?? throw new InvalidOperationException("Could not start baseliner-agent.exe.");
        var stdoutTask = process.StandardOutput.ReadToEndAsync(cancellationToken);
        var stderrTask = process.StandardError.ReadToEndAsync(cancellationToken);
        await process.WaitForExitAsync(cancellationToken);

        var stdout = await stdoutTask;
        var stderr = await stderrTask;
        if (process.ExitCode != 0)
        {
            throw new InvalidOperationException(string.IsNullOrWhiteSpace(stderr) ? stdout : stderr);
        }

        return stdout;
    }

    private string ResolveAgentExePath()
    {
        var currentProcess = Environment.ProcessPath;
        if (string.IsNullOrWhiteSpace(currentProcess))
        {
            throw new InvalidOperationException("Could not resolve tray executable path.");
        }

        var installDir = Path.GetDirectoryName(currentProcess)
            ?? throw new InvalidOperationException("Could not resolve install directory.");
        var agentExe = Path.Combine(installDir, "baseliner-agent.exe");
        if (!File.Exists(agentExe))
        {
            throw new FileNotFoundException("baseliner-agent.exe was not found next to the tray executable.", agentExe);
        }

        return agentExe;
    }

    private static string NormalizePipeName(string pipeName)
    {
        const string prefix = @"\\.\pipe\";
        return pipeName.StartsWith(prefix, StringComparison.OrdinalIgnoreCase)
            ? pipeName[prefix.Length..]
            : pipeName;
    }
}

internal static class SnapshotDataExtensions
{
    public static SnapshotData WithFallbackNote(this SnapshotData snapshot, string brokerError)
    {
        return new SnapshotData
        {
            Tier = snapshot.Tier,
            GeneratedAt = snapshot.GeneratedAt,
            RawJson = snapshot.RawJson,
            SourceLabel = string.IsNullOrWhiteSpace(brokerError)
                ? snapshot.SourceLabel
                : $"{snapshot.SourceLabel} (broker unavailable: {brokerError})",
            StatusSummary = snapshot.StatusSummary,
            IssuesSummary = snapshot.IssuesSummary,
            DetailsSummary = snapshot.DetailsSummary,
            IsOffline = snapshot.IsOffline,
        };
    }
}
