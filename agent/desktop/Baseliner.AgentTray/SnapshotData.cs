using System.Text.Json;
using System.Text.Json.Nodes;

namespace Baseliner.AgentTray;

public sealed class SnapshotData
{
    public required string Tier { get; init; }
    public required string GeneratedAt { get; init; }
    public required string RawJson { get; init; }
    public required string SourceLabel { get; init; }
    public required string StatusSummary { get; init; }
    public required string IssuesSummary { get; init; }
    public required string DetailsSummary { get; init; }
    public required bool IsOffline { get; init; }

    public static SnapshotData FromJson(string rawJson, string sourceLabel)
    {
        var root = JsonNode.Parse(rawJson) as JsonObject ?? new JsonObject();
        var tier = GetString(root, "tier") ?? "unknown";
        var generatedAt = GetString(root, "generated_at") ?? string.Empty;
        var issues = GetStringArray(root, "issues");
        var issuesSummary = issues.Count > 0 ? string.Join(", ", issues) : "none";

        var serviceState = GetString(root, "agent", "service_state") ?? "unknown";
        var enrolled = GetBoolean(root, "agent", "enrolled");
        var version = GetString(root, "agent", "version") ?? "unknown";
        var deviceId = GetString(root, "agent", "device_id") ?? "unknown";
        var queueDepth = GetInt(root, "statistics", "queued_reports");
        var lastRunAt = GetString(root, "policy", "last_run_at") ?? "unknown";
        var lastRunAgeSeconds = GetInt(root, "policy", "last_run_age_seconds");
        var lastHttpOkAt = GetString(root, "connection", "last_http_ok_at") ?? "unknown";
        var lastHttpOkAgeSeconds = GetInt(root, "connection", "last_http_ok_age_seconds");
        var isOffline = ComputeOffline(root, issues, serviceState);

        var statusSummary =
            $"Tier: {tier}{Environment.NewLine}" +
            $"Service: {serviceState}{Environment.NewLine}" +
            $"Enrolled: {FormatBool(enrolled)}{Environment.NewLine}" +
            $"Version: {version}{Environment.NewLine}" +
            $"Device ID: {deviceId}";

        var detailsSummary =
            $"Generated: {generatedAt}{Environment.NewLine}" +
            $"Source: {sourceLabel}{Environment.NewLine}" +
            $"Queued reports: {FormatNullableInt(queueDepth)}{Environment.NewLine}" +
            $"Last run: {lastRunAt} (age={FormatNullableInt(lastRunAgeSeconds)}s){Environment.NewLine}" +
            $"Last HTTP OK: {lastHttpOkAt} (age={FormatNullableInt(lastHttpOkAgeSeconds)}s)";

        return new SnapshotData
        {
            Tier = tier,
            GeneratedAt = generatedAt,
            RawJson = JsonSerializer.Serialize(root, new JsonSerializerOptions { WriteIndented = true }),
            SourceLabel = sourceLabel,
            StatusSummary = statusSummary,
            IssuesSummary = issuesSummary,
            DetailsSummary = detailsSummary,
            IsOffline = isOffline,
        };
    }

    private static bool ComputeOffline(
        JsonObject root,
        IReadOnlyList<string> issues,
        string serviceState)
    {
        var issueSet = new HashSet<string>(issues, StringComparer.OrdinalIgnoreCase);
        if (issueSet.Overlaps(
            new[]
            {
                "service_missing",
                "service_not_running",
                "last_http_ok_unknown",
                "http_stale",
                "http_stale_critical",
            }))
        {
            return true;
        }

        if (!string.IsNullOrWhiteSpace(serviceState) &&
            !string.Equals(serviceState, "RUNNING", StringComparison.OrdinalIgnoreCase))
        {
            return true;
        }

        var lastHttpOkAt = GetString(root, "connection", "last_http_ok_at");
        return string.IsNullOrWhiteSpace(lastHttpOkAt);
    }

    private static string FormatBool(bool? value) =>
        value.HasValue ? (value.Value ? "yes" : "no") : "unknown";

    private static string FormatNullableInt(int? value) =>
        value.HasValue ? value.Value.ToString() : "unknown";

    private static string? GetString(JsonNode? node, params string[] path)
    {
        var current = Traverse(node, path);
        var value = current?.GetValue<string?>();
        return string.IsNullOrWhiteSpace(value) ? null : value;
    }

    private static bool? GetBoolean(JsonNode? node, params string[] path)
    {
        var current = Traverse(node, path);
        return current is null ? null : current.GetValue<bool?>();
    }

    private static int? GetInt(JsonNode? node, params string[] path)
    {
        var current = Traverse(node, path);
        return current is null ? null : current.GetValue<int?>();
    }

    private static IReadOnlyList<string> GetStringArray(JsonNode? node, params string[] path)
    {
        var current = Traverse(node, path) as JsonArray;
        if (current is null)
        {
            return Array.Empty<string>();
        }

        return current
            .Select(item => item?.GetValue<string?>())
            .Where(item => !string.IsNullOrWhiteSpace(item))
            .Cast<string>()
            .ToArray();
    }

    private static JsonNode? Traverse(JsonNode? node, params string[] path)
    {
        var current = node;
        foreach (var segment in path)
        {
            current = current?[segment];
        }

        return current;
    }
}
