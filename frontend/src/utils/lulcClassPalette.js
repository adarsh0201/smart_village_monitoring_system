/**
 * Authoritative 8-class Land Cover palette & model metadata helpers.
 * Colors match backend `LULC_COLOR_PALETTE` (villages/views.py) used to render
 * both /api/villages/<id>/predicted-map/ and /api/satellite/villages/<id>/environment-raster/.
 */

export const DEFAULT_MODEL_ID = 'hist_gb_9feat_v2';
export const UNET_MODEL_ID = 'unet_dice_v1';

export const UNET_SCIENTIFIC_LIMITATION =
  'Experimental model. Evaluated against satellite-derived reference labels; independent human reference validation is pending.';

export const LULC_CLASS_PALETTE = Object.freeze([
  { classId: 10, name: 'Tree Cover', color: '#1b5e20' },
  { classId: 20, name: 'Shrubland', color: '#ffbb22' },
  { classId: 30, name: 'Grassland', color: '#ffeb3b' },
  { classId: 40, name: 'Cropland', color: '#4caf50' },
  { classId: 50, name: 'Built-up', color: '#f44336' },
  { classId: 60, name: 'Bare / Sparse Vegetation', color: '#9e9e9e' },
  { classId: 80, name: 'Permanent Water', color: '#2196f3' },
  { classId: 90, name: 'Herbaceous Wetland', color: '#0096a0' },
]);

const PALETTE_BY_ID = Object.fromEntries(
  LULC_CLASS_PALETTE.map((item) => [item.classId, item])
);

export function getLulcClassColor(classId, fallbackColor = '#9e9e9e') {
  const num = Number(classId);
  return PALETTE_BY_ID[num]?.color || fallbackColor;
}

export function getLulcClassName(classId, fallbackName = null) {
  const num = Number(classId);
  return PALETTE_BY_ID[num]?.name || fallbackName || `Class ${classId}`;
}

export const MODEL_DISPLAY_FALLBACK = Object.freeze({
  [DEFAULT_MODEL_ID]: {
    model_id: DEFAULT_MODEL_ID,
    shortLabel: 'Histogram Gradient Boosting',
    subtitle: 'Existing default model · Pixel-based classification',
    display_name: 'HistGradientBoosting (9-Feature Production)',
    architecture: 'HistGradientBoostingClassifier (pixel-based)',
    is_default: true,
    is_experimental: false,
    scientific_validation: 'BASELINE_PRODUCTION',
    features: 9,
    training_reference: 'ESA WorldCover 2021',
    limitations:
      'Pixel-based 9-feature production baseline; regional validation varies by state and boundary registry_status remains unverified.',
  },
  [UNET_MODEL_ID]: {
    model_id: UNET_MODEL_ID,
    shortLabel: 'U-Net',
    subtitle: 'Experimental deep learning model · Spatial semantic segmentation',
    display_name: 'LightweightUNet (41-Channel, CE + Dice)',
    architecture: 'LightweightUNet(in=41, out=8, base_width=32)',
    is_default: false,
    is_experimental: true,
    scientific_validation: 'CONDITIONAL',
    features: 41,
    training_reference: 'ESA WorldCover 2021 (86 development sites)',
    evaluation_scope: '10 independent geographic reference sites (Phase 6.4)',
    independent_eval_metrics: {
      accuracy: 0.7596,
      supported_macro_f1: 0.5133,
      supported_mean_iou: 0.3936,
      reference_dataset: 'ESA WorldCover 2021',
      evaluation_sites: 10,
      shadow_inference_villages: 20,
    },
    limitations: UNET_SCIENTIFIC_LIMITATION,
  },
});

export function resolveModelOptionMeta(modelId, availableModels = []) {
  const fallback = MODEL_DISPLAY_FALLBACK[modelId] || MODEL_DISPLAY_FALLBACK[DEFAULT_MODEL_ID];
  const remote = Array.isArray(availableModels)
    ? availableModels.find((m) => m?.model_id === modelId)
    : null;
  if (!remote) return fallback;
  return {
    ...fallback,
    ...remote,
    shortLabel: fallback.shortLabel,
    subtitle: fallback.subtitle,
  };
}

export function isLulcAnalyticsMatchingModel(lulcData, targetVillageId, selectedModelId) {
  if (!lulcData || !targetVillageId) return false;
  if (String(lulcData.village_id) !== String(targetVillageId)) return false;
  if (lulcData.model_id && lulcData.model_id !== selectedModelId) return false;
  return true;
}
