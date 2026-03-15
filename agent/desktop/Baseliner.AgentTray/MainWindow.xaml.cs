using System.Windows;

namespace Baseliner.AgentTray;

public partial class MainWindow : Window
{
    public event EventHandler? RefreshRequested;

    public MainWindow()
    {
        InitializeComponent();
    }

    public void RenderSnapshot(SnapshotData snapshot)
    {
        HeadlineText.Text = $"Baseliner Agent Status ({snapshot.Tier})";
        SourceText.Text = $"Source: {snapshot.SourceLabel}   Generated: {snapshot.GeneratedAt}";
        StatusText.Text = snapshot.StatusSummary + Environment.NewLine + Environment.NewLine + snapshot.DetailsSummary;
        IssuesText.Text = snapshot.IssuesSummary;
        RawJsonText.Text = snapshot.RawJson;
    }

    private void RefreshButton_OnClick(object sender, RoutedEventArgs e)
    {
        RefreshRequested?.Invoke(this, EventArgs.Empty);
    }

    private void CopyButton_OnClick(object sender, RoutedEventArgs e)
    {
        System.Windows.Clipboard.SetText(RawJsonText.Text ?? string.Empty);
    }

    private void CloseButton_OnClick(object sender, RoutedEventArgs e)
    {
        Hide();
    }
}
