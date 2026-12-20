import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_MODEL_ID,
  LULC_CLASS_PALETTE,
  UNET_MODEL_ID,
  getLulcClassColor,
  getLulcClassName,
  isLulcAnalyticsMatchingModel,
  resolveModelOptionMeta,
} from './lulcClassPalette.js';

test('LULC_CLASS_PALETTE preserves all 8 distinct WorldCover classes and backend raster colors', () => {
  assert.equal(LULC_CLASS_PALETTE.length, 8);
  assert.deepEqual(
    LULC_CLASS_PALETTE.map((c) => c.classId),
    [10, 20, 30, 40, 50, 60, 80, 90]
  );
  // Shrubland and Grassland must remain separate
  assert.equal(getLulcClassName(20), 'Shrubland');
  assert.equal(getLulcClassColor(20), '#ffbb22');
  assert.equal(getLulcClassName(30), 'Grassland');
  assert.equal(getLulcClassColor(30), '#ffeb3b');
});

test('resolveModelOptionMeta preserves default HGB and verified U-Net Phase 6.4 metrics', () => {
  assert.equal(DEFAULT_MODEL_ID, 'hist_gb_9feat_v2');
  assert.equal(UNET_MODEL_ID, 'unet_dice_v1');

  const hgb = resolveModelOptionMeta(DEFAULT_MODEL_ID, []);
  assert.equal(hgb.is_default, true);
  assert.equal(hgb.shortLabel, 'Histogram Gradient Boosting');

  const unet = resolveModelOptionMeta(UNET_MODEL_ID, []);
  assert.equal(unet.is_experimental, true);
  assert.equal(unet.shortLabel, 'U-Net');
  assert.equal(unet.independent_eval_metrics.accuracy, 0.7596);
  assert.equal(unet.independent_eval_metrics.supported_macro_f1, 0.5133);
  assert.equal(unet.independent_eval_metrics.supported_mean_iou, 0.3936);
});

test('isLulcAnalyticsMatchingModel rejects mismatched village_id or model_id', () => {
  assert.equal(
    isLulcAnalyticsMatchingModel({ village_id: 2, model_id: 'unet_dice_v1' }, 2, 'unet_dice_v1'),
    true
  );
  assert.equal(
    isLulcAnalyticsMatchingModel({ village_id: 2, model_id: 'hist_gb_9feat_v2' }, 2, 'unet_dice_v1'),
    false
  );
  assert.equal(
    isLulcAnalyticsMatchingModel({ village_id: 3, model_id: 'unet_dice_v1' }, 2, 'unet_dice_v1'),
    false
  );
});
