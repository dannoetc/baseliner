using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;
using System.IO;
using System.Windows;
using System.Windows.Threading;
using Forms = System.Windows.Forms;

namespace Baseliner.AgentTray;

public sealed class TrayController : IDisposable
{
    private readonly System.Windows.Application _application;
    private readonly RuntimeOptions _options;
    private readonly BrokerClient _brokerClient;
    private readonly StartupRegistration _startupRegistration;
    private readonly DispatcherTimer _refreshTimer;
    private readonly Icon _healthyIcon;
    private readonly Icon _offlineIcon;

    private Forms.NotifyIcon? _notifyIcon;
    private Forms.ToolStripMenuItem? _startupItem;
    private MainWindow? _window;
    private SnapshotData? _latestSnapshot;
    private bool _isExiting;

    public TrayController(System.Windows.Application application, RuntimeOptions options)
    {
        _application = application;
        _options = options;
        _brokerClient = new BrokerClient(options);
        _startupRegistration = new StartupRegistration(options);
        _healthyIcon = LoadTrayIcon(grayscale: false);
        _offlineIcon = LoadTrayIcon(grayscale: true);
        _refreshTimer = new DispatcherTimer
        {
            Interval = TimeSpan.FromSeconds(options.RefreshSeconds),
        };
        _refreshTimer.Tick += async (_, _) => await RefreshAsync(showSuccessBalloon: false);
    }

    public void Start()
    {
        _notifyIcon = new Forms.NotifyIcon
        {
            Text = "Baseliner Agent",
            Visible = true,
            Icon = _healthyIcon,
            ContextMenuStrip = BuildMenu(),
        };
        _notifyIcon.DoubleClick += (_, _) => ShowWindow();

        _refreshTimer.Start();
        _ = RefreshAsync(showSuccessBalloon: false);
    }

    public void Dispose()
    {
        _refreshTimer.Stop();
        if (_notifyIcon is not null)
        {
            _notifyIcon.Visible = false;
            _notifyIcon.Dispose();
            _notifyIcon = null;
        }
        _healthyIcon.Dispose();
        _offlineIcon.Dispose();
    }

    private Forms.ContextMenuStrip BuildMenu()
    {
        var menu = new Forms.ContextMenuStrip();

        var statusItem = new Forms.ToolStripMenuItem("Open Status");
        statusItem.Click += (_, _) => ShowWindow();
        menu.Items.Add(statusItem);

        var refreshItem = new Forms.ToolStripMenuItem("Refresh");
        refreshItem.Click += async (_, _) => await RefreshAsync(showSuccessBalloon: true);
        menu.Items.Add(refreshItem);

        var logsItem = new Forms.ToolStripMenuItem("Open Logs Folder");
        logsItem.Click += (_, _) => OpenPath(_brokerClient.GetLogsDirectory());
        menu.Items.Add(logsItem);

        var supportBundleItem = new Forms.ToolStripMenuItem("Create Support Bundle");
        supportBundleItem.Click += async (_, _) => await CreateSupportBundleAsync();
        menu.Items.Add(supportBundleItem);

        _startupItem = new Forms.ToolStripMenuItem("Start at Login")
        {
            Checked = _startupRegistration.IsEnabled(),
            CheckOnClick = false,
        };
        _startupItem.Click += (_, _) => ToggleStartup();
        menu.Items.Add(_startupItem);

        menu.Items.Add(new Forms.ToolStripSeparator());

        var exitItem = new Forms.ToolStripMenuItem("Exit");
        exitItem.Click += (_, _) => ExitApplication();
        menu.Items.Add(exitItem);

        return menu;
    }

    private async Task RefreshAsync(bool showSuccessBalloon)
    {
        try
        {
            var snapshot = await _brokerClient.GetSnapshotAsync(CancellationToken.None);
            _latestSnapshot = snapshot;
            ApplySnapshot(snapshot);
            if (showSuccessBalloon)
            {
                ShowBalloon("Baseliner Agent", "Status refreshed.");
            }
        }
        catch (Exception ex)
        {
            ShowBalloon("Baseliner Agent", $"Status refresh failed: {ex.Message}", Forms.ToolTipIcon.Warning);
        }
    }

    private void ApplySnapshot(SnapshotData snapshot)
    {
        if (_notifyIcon is not null)
        {
            _notifyIcon.Icon = IconForSnapshot(snapshot);
            _notifyIcon.Text = TruncateTooltip($"Baseliner Agent: {snapshot.Tier}");
        }

        if (_window is not null)
        {
            _window.RenderSnapshot(snapshot);
        }
    }

    private void ShowWindow()
    {
        if (_window is null)
        {
            _window = new MainWindow();
            _window.RefreshRequested += async (_, _) => await RefreshAsync(showSuccessBalloon: false);
            _window.Closing += (sender, args) =>
            {
                if (_isExiting)
                {
                    return;
                }

                args.Cancel = true;
                if (sender is Window window)
                {
                    window.Hide();
                }
            };
        }

        if (_latestSnapshot is not null)
        {
            _window.RenderSnapshot(_latestSnapshot);
        }

        _window.Show();
        _window.Activate();
    }

    private async Task CreateSupportBundleAsync()
    {
        try
        {
            var bundlePath = await _brokerClient.CreateSupportBundleAsync(CancellationToken.None);
            ShowBalloon("Baseliner Agent", $"Support bundle created: {Path.GetFileName(bundlePath)}");
            OpenPath(bundlePath);
        }
        catch (Exception ex)
        {
            ShowBalloon("Baseliner Agent", $"Support bundle failed: {ex.Message}", Forms.ToolTipIcon.Warning);
        }
    }

    private void ToggleStartup()
    {
        try
        {
            var enable = !_startupRegistration.IsEnabled();
            _startupRegistration.SetEnabled(enable);
            if (_startupItem is not null)
            {
                _startupItem.Checked = enable;
            }

            ShowBalloon(
                "Baseliner Agent",
                enable ? "Tray autostart enabled." : "Tray autostart disabled.");
        }
        catch (Exception ex)
        {
            ShowBalloon("Baseliner Agent", $"Startup toggle failed: {ex.Message}", Forms.ToolTipIcon.Warning);
        }
    }

    private void ExitApplication()
    {
        _isExiting = true;
        _window?.Close();
        _window = null;
        _application.Shutdown();
    }

    private static void OpenPath(string path)
    {
        if (string.IsNullOrWhiteSpace(path))
        {
            return;
        }

        if (Directory.Exists(path))
        {
            Process.Start(new ProcessStartInfo
            {
                FileName = path,
                UseShellExecute = true,
            });
            return;
        }

        if (File.Exists(path))
        {
            Process.Start(new ProcessStartInfo
            {
                FileName = "explorer.exe",
                Arguments = $"/select,\"{path}\"",
                UseShellExecute = true,
            });
        }
    }

    private void ShowBalloon(string title, string message, Forms.ToolTipIcon icon = Forms.ToolTipIcon.Info)
    {
        _notifyIcon?.ShowBalloonTip(4000, title, message, icon);
    }

    private Icon IconForSnapshot(SnapshotData snapshot)
    {
        return snapshot.IsOffline ? _offlineIcon : _healthyIcon;
    }

    private static Icon LoadTrayIcon(bool grayscale)
    {
        try
        {
            var currentProcess = Environment.ProcessPath;
            if (!string.IsNullOrWhiteSpace(currentProcess))
            {
                var exeDir = Path.GetDirectoryName(currentProcess);
                if (!string.IsNullOrWhiteSpace(exeDir))
                {
                    var assetPath = Path.Combine(exeDir, "baseliner_assets", "tray_logo.png");
                    if (File.Exists(assetPath))
                    {
                        using var source = new Bitmap(assetPath);
                        using var bitmap = grayscale ? CreateGrayscaleBitmap(source) : new Bitmap(source);
                        var handle = bitmap.GetHicon();
                        try
                        {
                            using var tempIcon = Icon.FromHandle(handle);
                            return (Icon)tempIcon.Clone();
                        }
                        finally
                        {
                            DestroyIcon(handle);
                        }
                    }
                }
            }
        }
        catch
        {
        }

        return (Icon)SystemIcons.Application.Clone();
    }

    private static Bitmap CreateGrayscaleBitmap(Bitmap source)
    {
        var output = new Bitmap(source.Width, source.Height);
        using var graphics = Graphics.FromImage(output);
        var matrix = new System.Drawing.Imaging.ColorMatrix(
            new[]
            {
                new[] { 0.299f, 0.299f, 0.299f, 0f, 0f },
                new[] { 0.587f, 0.587f, 0.587f, 0f, 0f },
                new[] { 0.114f, 0.114f, 0.114f, 0f, 0f },
                new[] { 0f, 0f, 0f, 1f, 0f },
                new[] { 0f, 0f, 0f, 0f, 1f },
            });
        using var attributes = new System.Drawing.Imaging.ImageAttributes();
        attributes.SetColorMatrix(matrix);
        graphics.DrawImage(
            source,
            new Rectangle(0, 0, output.Width, output.Height),
            0,
            0,
            source.Width,
            source.Height,
            GraphicsUnit.Pixel,
            attributes);
        return output;
    }

    [DllImport("user32.dll", SetLastError = true)]
    private static extern bool DestroyIcon(IntPtr handle);

    private static string TruncateTooltip(string value)
    {
        const int maxLength = 63;
        return value.Length <= maxLength ? value : value[..maxLength];
    }
}
