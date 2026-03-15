namespace Baseliner.AgentTray;

public partial class App : System.Windows.Application
{
    private TrayController? _trayController;

    protected override void OnStartup(System.Windows.StartupEventArgs e)
    {
        base.OnStartup(e);
        ShutdownMode = System.Windows.ShutdownMode.OnExplicitShutdown;

        var options = RuntimeOptions.Parse(e.Args);
        _trayController = new TrayController(this, options);
        _trayController.Start();
    }

    protected override void OnExit(System.Windows.ExitEventArgs e)
    {
        _trayController?.Dispose();
        _trayController = null;
        base.OnExit(e);
    }
}
