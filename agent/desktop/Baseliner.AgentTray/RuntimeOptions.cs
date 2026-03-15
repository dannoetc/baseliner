using System.Globalization;
using System.IO;

namespace Baseliner.AgentTray;

public sealed record RuntimeOptions(
    string ConfigPath,
    string StateDir,
    string PipeName,
    int RefreshSeconds)
{
    public static RuntimeOptions Parse(string[] args)
    {
        var programData = Environment.GetFolderPath(Environment.SpecialFolder.CommonApplicationData);
        if (string.IsNullOrWhiteSpace(programData))
        {
            programData = @"C:\ProgramData";
        }

        var defaultStateDir = Path.Combine(programData, "Baseliner");
        var defaultConfigPath = Path.Combine(defaultStateDir, "agent.toml");
        var configPath = defaultConfigPath;
        var stateDir = defaultStateDir;
        var pipeName = @"\\.\pipe\BaselinerAgent.Ui.v1";
        var refreshSeconds = 5;

        for (var index = 0; index < args.Length; index += 1)
        {
            var arg = args[index];
            if (arg.Equals("--config", StringComparison.OrdinalIgnoreCase) && index + 1 < args.Length)
            {
                configPath = args[++index];
                continue;
            }

            if (arg.Equals("--state-dir", StringComparison.OrdinalIgnoreCase) && index + 1 < args.Length)
            {
                stateDir = args[++index];
                continue;
            }

            if (arg.Equals("--pipe-name", StringComparison.OrdinalIgnoreCase) && index + 1 < args.Length)
            {
                pipeName = args[++index];
                continue;
            }

            if (arg.Equals("--refresh-seconds", StringComparison.OrdinalIgnoreCase) && index + 1 < args.Length)
            {
                if (int.TryParse(args[++index], NumberStyles.Integer, CultureInfo.InvariantCulture, out var parsed))
                {
                    refreshSeconds = Math.Max(2, parsed);
                }
            }
        }

        return new RuntimeOptions(
            ConfigPath: configPath,
            StateDir: stateDir,
            PipeName: pipeName,
            RefreshSeconds: refreshSeconds);
    }
}
