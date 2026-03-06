import type { IntegrationInsightAffectedAsset, IntegrationInsightSummary } from "./adminApi";

const normalizeText = (value: unknown): string | null => {
  const normalized = String(value ?? "").trim();
  return normalized ? normalized : null;
};

export function getIntegrationInsightAffectedAssets(
  insight: Pick<IntegrationInsightSummary, "affected_assets" | "evidence">
): IntegrationInsightAffectedAsset[] {
  const directAssets = Array.isArray(insight.affected_assets) ? insight.affected_assets : [];
  if (directAssets.length > 0) {
    return directAssets.filter(
      (asset) => !!normalizeText(asset.display_name) || !!normalizeText(asset.device_id)
    );
  }

  const evidence = insight.evidence ?? {};
  const sampleNames = Array.isArray(evidence.sample_machine_names)
    ? evidence.sample_machine_names.map(normalizeText).filter((value): value is string => !!value)
    : [];
  const matchedDeviceIds = Array.isArray(evidence.matched_device_ids)
    ? evidence.matched_device_ids.map(normalizeText).filter((value): value is string => !!value)
    : [];
  const fallbackCount = Math.min(10, Math.max(sampleNames.length, matchedDeviceIds.length));
  const fallback: IntegrationInsightAffectedAsset[] = [];
  for (let idx = 0; idx < fallbackCount; idx += 1) {
    const displayName = sampleNames[idx] ?? null;
    const deviceId = matchedDeviceIds[idx] ?? null;
    if (!displayName && !deviceId) continue;
    fallback.push({
      display_name: displayName,
      device_id: deviceId,
      asset_external_id: null,
    });
  }
  return fallback;
}

export function getIntegrationInsightAffectedAssetLabels(
  insight: Pick<IntegrationInsightSummary, "affected_assets" | "evidence">,
  limit = 3
): string[] {
  return getIntegrationInsightAffectedAssets(insight)
    .slice(0, Math.max(0, limit))
    .map((asset) => normalizeText(asset.display_name) || normalizeText(asset.device_id))
    .filter((value): value is string => !!value);
}
