/* Shared deterministic 60FPS HTML5 Canvas kit for ContentFlow motion cards.
 * Browser export: window.CanvasKit | CommonJS export: module.exports
 */
(function (root) {
  'use strict';

  const DEFAULT_FONT = '"Noto Sans CJK SC", "Noto Sans SC", sans-serif';
  const SUBTITLE_SAFE_Y = 900;

  function clamp01(v) { return Math.max(0, Math.min(1, Number(v) || 0)); }
  function lerp(a, b, t) { return a + (b - a) * t; }
  function easeOutCubic(x) { const t = clamp01(x); return 1 - Math.pow(1 - t, 3); }
  function easeOutBack(x, overshoot = 1.70158) {
    const t = clamp01(x) - 1;
    return 1 + (overshoot + 1) * t * t * t + overshoot * t * t;
  }

  function rrect(ctx, x, y, w, h, r) {
    const rad = Math.max(0, Math.min(Number(r) || 0, Math.min(w, h) / 2));
    if (typeof ctx.save === 'function') ctx.save();
    try {
      ctx.beginPath();
      if (typeof ctx.roundRect === 'function') {
        ctx.roundRect(x, y, w, h, rad);
        return;
      }
      ctx.moveTo(x + rad, y);
      ctx.arcTo(x + w, y, x + w, y + h, rad);
      ctx.arcTo(x + w, y + h, x, y + h, rad);
      ctx.arcTo(x, y + h, x, y, rad);
      ctx.arcTo(x, y, x + w, y, rad);
      ctx.closePath();
    } finally {
      if (typeof ctx.restore === 'function') ctx.restore();
    }
  }

  function txt(ctx, text, x, y, sizeOrOpts = 28, weight = '700', color = '#0F172A', align = 'left', baseline = 'alphabetic') {
    const o = typeof sizeOrOpts === 'object' && sizeOrOpts !== null
      ? sizeOrOpts
      : { size: sizeOrOpts, weight, color, align, baseline };
    if (typeof ctx.save === 'function') ctx.save();
    try {
      ctx.fillStyle = o.color || '#0F172A';
      ctx.font = `${o.weight || '700'} ${o.size || 28}px ${o.fontFamily || DEFAULT_FONT}`;
      ctx.textAlign = o.align || 'left';
      ctx.textBaseline = o.baseline || 'alphabetic';
      if (o.maxWidth) ctx.fillText(String(text), x, y, o.maxWidth);
      else ctx.fillText(String(text), x, y);
    } finally {
      if (typeof ctx.restore === 'function') ctx.restore();
    }
  }

  function badge(ctx, x, y, w, h, label, opts = {}) {
    if (typeof ctx.save === 'function') ctx.save();
    try {
      rrect(ctx, x, y, w, h, opts.radius !== undefined ? opts.radius : Math.min(18, h / 2));
      ctx.fillStyle = opts.fill || '#059669';
      ctx.fill();
      if (opts.stroke) {
        ctx.lineWidth = opts.lineWidth || 2.5;
        ctx.strokeStyle = opts.stroke;
        ctx.stroke();
      }
      txt(ctx, label, x + w / 2, y + h / 2 + 1, {
        size: opts.fontSize || Math.round(h * 0.5),
        weight: opts.weight || '900',
        color: opts.color || '#FFFFFF',
        align: 'center',
        baseline: 'middle',
        maxWidth: Math.max(24, w - 20),
      });
    } finally {
      if (typeof ctx.restore === 'function') ctx.restore();
    }
  }

  function progressBar(ctx, x, y, w, h, ratio, opts = {}) {
    const pct = clamp01(ratio);
    const radius = opts.radius !== undefined ? opts.radius : h / 2;
    if (typeof ctx.save === 'function') ctx.save();
    try {
      rrect(ctx, x, y, w, h, radius);
      ctx.fillStyle = opts.trackColor || 'rgba(15, 23, 42, 0.08)';
      ctx.fill();
      const fillW = pct > 0 ? Math.min(w, Math.max(opts.minFillWidth || h, w * pct)) : 0;
      if (fillW > 0) {
        rrect(ctx, x, y, fillW, h, radius);
        ctx.fillStyle = opts.fillColor || '#059669';
        ctx.fill();
      }
      if (opts.showPercent) {
        txt(ctx, `${Math.round(pct * 100)}%`, opts.labelX !== undefined ? opts.labelX : x + w + 16, y + h - 2, {
          size: opts.labelSize || 26,
          weight: opts.labelWeight || '900',
          color: opts.labelColor || opts.fillColor || '#059669',
          align: opts.labelAlign || 'left',
        });
      }
    } finally {
      if (typeof ctx.restore === 'function') ctx.restore();
    }
  }

  function fillCard(ctx, x, y, w, h, r, stroke, shadow = 'rgba(15, 23, 42, 0.08)') {
    if (typeof ctx.save === 'function') ctx.save();
    try {
      rrect(ctx, x, y, w, h, r);
      ctx.fillStyle = '#FFFFFF';
      ctx.shadowColor = shadow;
      ctx.shadowBlur = 24;
      ctx.shadowOffsetY = 8;
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.shadowOffsetY = 0;
      ctx.lineWidth = 3;
      ctx.strokeStyle = stroke;
      ctx.stroke();
    } finally {
      if (typeof ctx.restore === 'function') ctx.restore();
    }
  }

  function mountMotionCard(spec) {
    const {
      fps = 60, durationSec, width = 1920, height = 1080,
      canvas: explicitCanvas = null, canvasId = 'stage', sound, ready = null, draw,
    } = spec || {};
    if (typeof draw !== 'function') throw new TypeError('mountMotionCard requires a draw(ctx, t, meta) function');
    const duration = Number(durationSec);
    if (!Number.isFinite(duration) || duration <= 0) throw new RangeError('mountMotionCard requires positive durationSec');

    const host = (spec && spec.windowObj) || (typeof window !== 'undefined' ? window : root);
    const doc = (spec && spec.documentObj)
      || (host && host.document)
      || (typeof document !== 'undefined' ? document : null);
    const canvas = explicitCanvas || (doc && (doc.getElementById(canvasId) || doc.querySelector('canvas')));
    if (!canvas) throw new Error(`Canvas element '#${canvasId}' not found`);
    canvas.width = width;
    canvas.height = height;
    const ctx = canvas.getContext('2d');
    const meta = { width, height, fps, durationSec: duration };

    const drawAt = (t) => draw(ctx, Math.max(0, Math.min(duration, Number(t) || 0)), meta);
    const renderFrame = (frameIdx, frameFps = fps) => drawAt((Number(frameIdx) || 0) / (Number(frameFps) || fps));

    const fontsReady = doc && doc.fonts && doc.fonts.ready
      ? Promise.resolve(doc.fonts.ready)
      : Promise.resolve();
    const userReady = typeof ready === 'function'
      ? Promise.resolve().then(() => ready())
      : Promise.resolve(ready);
    const readyPromise = Promise.all([fontsReady, userReady]).then(() => {
      drawAt(0);
    });

    if (host) {
      const existingStory = host.story && typeof host.story === 'object' ? host.story : {};
      const resolvedSound = sound !== undefined
        ? sound
        : (existingStory.sound !== undefined ? existingStory.sound : null);
      host.story = Object.assign({}, existingStory, { sound: resolvedSound });
      host.motionCardsReady = readyPromise;
      host.motionCards = { duration, fps, width, height, draw: drawAt, renderFrame };
      host.__RENDER_FRAME__ = renderFrame;
    }
    return { canvas, ctx, duration, fps, width, height, draw: drawAt, renderFrame, ready: readyPromise };
  }

  function renderVoteCard(ctx, t, config = {}) {
    const W = config.width || 1920;
    const H = config.height || 1080;
    const theme = config.theme || {};
    const stops = theme.bgStops || ['#F0FDF4', '#EFF6FF', '#FFFBEB'];

    ctx.clearRect(0, 0, W, H);
    const bg = ctx.createLinearGradient(0, 0, W, H);
    bg.addColorStop(0, stops[0]);
    bg.addColorStop(0.55, stops[1] || stops[0]);
    bg.addColorStop(1, stops[2] || stops[1] || stops[0]);
    ctx.fillStyle = bg;
    ctx.fillRect(0, 0, W, H);

    ctx.strokeStyle = theme.gridColor || 'rgba(5, 150, 105, 0.06)';
    ctx.lineWidth = 1.5;
    for (let x = 0; x <= W; x += 72) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
    for (let y = 0; y <= H; y += 72) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }

    // All panels stop at y=862 to keep y=900..1080 subtitle safe zone 100% unobstructed.
    fillCard(ctx, 88, 38, 1744, 104, 24, theme.borderColor || '#10B981', 'rgba(5, 150, 105, 0.12)');
    badge(ctx, 118, 62, 348, 56, config.badgeText || '原创短剧 · Ep1', { fill: theme.badgeFill || '#059669', radius: 16, fontSize: 28 });
    txt(ctx, config.headline || '评论区扣 A / B / C 投出下集高能主线！', 494, 102, 33, '900', '#0F172A');

    fillCard(ctx, 88, 170, 1126, 692, 28, theme.leftStroke || '#A7F3D0');
    txt(ctx, config.promptTitle || '评论区扣 A / B / C，高票选项直接拍进下集', 132, 228, 29, '800', theme.promptColor || '#065F46');

    const options = Array.isArray(config.options) && config.options.length ? config.options : [
      { key: 'A', title: '选项 A 主线展开', sub: '高能反转路线', pct: 0.46, color: '#0284C7', bg: '#F0F9FF', stroke: '#38BDF8', start: 0.6 },
      { key: 'B', title: '选项 B 彩蛋支线', sub: '口碑呼声路线', pct: 0.34, color: '#059669', bg: '#F0FDF4', stroke: '#34D399', start: 1.8 },
      { key: 'C', title: '选项 C 隐藏伏笔', sub: '悬念揭晓路线', pct: 0.20, color: '#D97706', bg: '#FFFBEB', stroke: '#FBBF24', start: 3.0 },
    ];
    options.slice(0, 3).forEach((op, i) => {
      const start = op.start !== undefined ? op.start : 0.6 + i * 1.2;
      if (t < start) return;
      const slide = easeOutCubic((t - start) / 0.55);
      const y = 262 + i * 192;
      ctx.save();
      ctx.globalAlpha = clamp01((t - start) / 0.25);
      ctx.translate((1 - slide) * -44, 0);
      rrect(ctx, 130, y, 1042, 166, 22);
      ctx.fillStyle = op.bg || '#F8FAFC';
      ctx.fill();
      ctx.lineWidth = 3;
      ctx.strokeStyle = op.stroke || op.color || '#38BDF8';
      ctx.stroke();
      badge(ctx, 158, y + 36, 92, 92, op.key || String.fromCharCode(65 + i), { fill: op.color || '#0284C7', radius: 22, fontSize: 50 });
      txt(ctx, op.title || '', 276, y + 66, 29, '900', '#0F172A');
      txt(ctx, op.sub || '', 276, y + 108, 22, '600', '#475569');
      const barRatio = easeOutCubic((t - start - 0.35) / 1.25) * clamp01(op.pct);
      progressBar(ctx, 276, y + 128, 742, 18, barRatio, {
        fillColor: op.color || '#0284C7', showPercent: true, labelX: 1142, labelAlign: 'right', labelSize: 27,
      });
      ctx.restore();
    });

    const drawBox = (x, y, w, h, r, fill, stroke, lw = 2.5) => {
      rrect(ctx, x, y, w, h, r); ctx.fillStyle = fill; ctx.fill();
      ctx.lineWidth = lw; ctx.strokeStyle = stroke; ctx.stroke();
    };
    fillCard(ctx, 1246, 170, 586, 692, 28, theme.rightStroke || '#FDE68A');
    const ms = config.milestone || {};
    drawBox(1284, 208, 510, 352, 22, ms.bg || '#FFFBEB', ms.stroke || '#F59E0B');
    txt(ctx, ms.title || '本集里程碑战绩', 1539, 266, 31, '900', ms.titleColor || '#92400E', 'center');
    (Array.isArray(ms.items) ? ms.items.slice(0, 4) : []).forEach((item, idx) => {
      const e = typeof item === 'string' ? { text: item } : item;
      txt(ctx, e.text || '', 1314, 334 + idx * 56, e.size || 24, e.weight || '700', e.color || '#1E293B');
    });

    const cta = config.cta || {};
    const pulse = cta.pulse === false ? 1 : (0.91 + 0.09 * Math.sin(t * 5.5));
    drawBox(1284, 590, 510, 236, 22, cta.fill || `rgba(15, 118, 110, ${pulse.toFixed(3)})`, cta.stroke || '#6EE7B7', 3);
    const ctaLines = Array.isArray(cta.lines) && cta.lines.length ? cta.lines.slice(0, 3) : [
      { text: '100% 原创更新 · 欢迎催更', color: '#CCFBF1', size: 28, weight: '900' },
      { text: '高赞神评直接写进下一集彩蛋', color: '#FEF08A', size: 27, weight: '900' },
      { text: '一键三连 / 投币解锁续集', color: '#FFFFFF', size: 25, weight: '700' },
    ];
    ctaLines.forEach((line, idx) => {
      const e = typeof line === 'string' ? { text: line } : line;
      txt(ctx, e.text || '', 1539, 650 + idx * 62, e.size || 27, e.weight || '900', e.color || '#FFFFFF', 'center');
    });
  }

  const CanvasKit = {
    DEFAULT_FONT, SUBTITLE_SAFE_Y, clamp01, lerp, easeOutCubic, easeOutBack,
    rrect, txt, badge, progressBar, mountMotionCard, renderVoteCard,
  };
  if (typeof window !== 'undefined') window.CanvasKit = CanvasKit;
  if (typeof module !== 'undefined' && module.exports) module.exports = CanvasKit;
})(typeof globalThis !== 'undefined' ? globalThis : this);
