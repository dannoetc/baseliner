using Microsoft.Win32;

namespace Baseliner.AgentTray;

public sealed class StartupRegistration
{
    private const string RunKeyPath = @"Software\Microsoft\Windows\CurrentVersion\Run";
    private const string ValueName = "BaselinerAgentTray";

    private readonly RuntimeOptions _options;

    public StartupRegistration(RuntimeOptions options)
    {
        _options = options;
    }

    public bool IsEnabled()
    {
        using var key = Registry.CurrentUser.OpenSubKey(RunKeyPath, writable: false);
        var value = key?.GetValue(ValueName) as string;
        return !string.IsNullOrWhiteSpace(value);
    }

    public void SetEnabled(bool enabled)
    {
        using var key = Registry.CurrentUser.CreateSubKey(RunKeyPath, writable: true);
        if (key is null)
        {
            throw new InvalidOperationException("Could not open current-user startup registry key.");
        }

        if (!enabled)
        {
            key.DeleteValue(ValueName, throwOnMissingValue: false);
            return;
        }

        key.SetValue(ValueName, BuildStartupCommand());
    }

    private string BuildStartupCommand()
    {
        var exePath = Environment.ProcessPath;
        if (string.IsNullOrWhiteSpace(exePath))
        {
            throw new InvalidOperationException("Could not resolve tray executable path.");
        }

        return string.Join(
            " ",
            Quote(exePath),
            "--config",
            Quote(_options.ConfigPath),
            "--state-dir",
            Quote(_options.StateDir),
            "--pipe-name",
            Quote(_options.PipeName),
            "--refresh-seconds",
            _options.RefreshSeconds.ToString());
    }

    private static string Quote(string value)
    {
        return "\"" + value.Replace("\"", "\\\"") + "\"";
    }
}
