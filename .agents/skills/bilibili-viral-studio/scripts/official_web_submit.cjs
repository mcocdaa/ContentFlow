#!/usr/bin/env node
'use strict';

/**
 * Parameterized Bilibili Official Creator Center web submission tool (K20/K23).
 *
 * Automates the official `/platform/upload/video/frame` form while preserving all
 * battle-tested Creator Center guards:
 * - Zero external scratch dependency (`--project` parses `brief.json` + `delivery/bilibili.md`,
 *   or `--meta` reads a standalone JSON file).
 * - Optional official activity topic binding (`--topic` / `--topic-id`, auto-read from
 *   `brief.json` `bilibili_topic_name` / `bilibili_topic_id`) with automatic 9-tag slot
 *   reservation and graceful fallback when a topic chip is unavailable on the category.
 * - Default safe `--dry` mode fills and validates the entire form without clicking `立即投稿`.
 * - `--submit` performs strict pre-submit DOM validation, submits ONCE, aborts immediately
 *   with exit code 3 on any CAPTCHA or login redirect (NEVER bypasses/solves), and writes
 *   a zero-PII `0o600` receipt to `<project>/output/creator-reconciliation/official-form.json`.
 */

const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const EXIT_CODES = Object.freeze({
  OK: 0,
  FATAL: 1,
  USAGE: 2,
  CAPTCHA_OR_LOGIN: 3,
  SUBMIT_REJECTED: 4,
});

const DEFAULT_MIN_DESC_LEN = 300;
const DEFAULT_AI_DECLARATION = '含AI生成内容';
const MAX_TOTAL_TAGS = 10;
const MAX_TOPIC_NAME_LEN = 40;
const TOPIC_BADGE_TOKENS = Object.freeze(['活动', '推荐', '热门', '热', '新', '奖', '有奖', '官方', '限时', '必看']);
const DEFAULT_PROXY = 'http://127.0.0.1:7890';
const DEFAULT_PLAYWRIGHT_SUBPATH =
  '.cache/pnpm/dlx/6856c4ef780a4e94ed37d8c95a41bb3218adc5e8d063e9337d8736720fe776cf/1a1ce8daecf-41c67/node_modules/.pnpm/playwright-core@1.65.0/node_modules/playwright-core';
const DEFAULT_CHROMIUM_SUBPATH = '.cache/ms-playwright/chromium-1254/chrome-linux64/chrome';
const DEFAULT_STORAGE_STATE_SUBPATH = '.contentflow/accounts/bilibili/storage_state.json';

const CREATOR_UPLOAD_URL = 'https://member.bilibili.com/platform/upload/video/frame';
const CAPTCHA_SELECTORS = '.geetest_panel, .geetest_box, .bili-mini-mask, .risk-captcha, [id*="wordverify"]';

const BILIBILI_TID_MAP = Object.freeze({
  '计算机技术': 231,
  '科技综合': 231,
  '科学科普': 201,
  '社科·法律·心理': 124,
  '校园学习': 208,
  '野生技术协会': 122,
  '数码': 95,
  '软件应用': 230,
  '人工智能': 231,
  '宅舞': 20,
  'MMD·3D': 25,
  '手办·模玩': 210,
  '短片·手书': 47,
});
const DEFAULT_BILIBILI_TID = 231;

const USAGE_TEXT = `Usage:
  node .agents/skills/bilibili-viral-studio/scripts/official_web_submit.cjs --project <dir> --schedule-at <YYYY-MM-DDTHH:MM:SS+08:00> [options]
  node .agents/skills/bilibili-viral-studio/scripts/official_web_submit.cjs --meta <json_path> [options]

Required input (choose exactly one):
  --project <dir>                 Project directory containing brief.json and delivery/bilibili.md
  --meta <json_path>              Standalone submission metadata JSON file

Schedule, category & topic:
  --schedule-at <iso_cst>         Scheduled publish timestamp with timezone (e.g. 2026-12-10T18:30:00+08:00);
                                  required with --project, optional override with --meta
  --category <name>               Override Bilibili web top-level category (e.g. 动画, 知识, 科技数码)
  --topic <name>                  Optional Bilibili activity topic name (e.g. UP动画剧场; auto-read from
                                  brief.json bilibili_topic_name when present; pass "none" to disable)
  --topic-id <id>                 Optional Bilibili activity topic ID (positive integer, e.g. 1186234;
                                  auto-read from brief.json bilibili_topic_id when present)

Execution mode:
  --dry                           Fill and validate DOM without clicking 立即投稿 (default)
  --submit                        Perform strict pre-submit validation and submit ONCE
  --skip-quality-gate             Bypass <project>/output/quality_check.json gate under --submit

Runtime & environment options:
  --artifacts-dir <dir>           Optional directory for diagnostic screenshots (disabled by default)
  --proxy <url>                   HTTP proxy server (default: $BILIBILI_PROXY or ${DEFAULT_PROXY}; pass "none" to disable)
  --storage-state <path>          Playwright storageState JSON (default: $BILIBILI_STORAGE_STATE or ~/${DEFAULT_STORAGE_STATE_SUBPATH})
  --playwright-module <path>      Playwright module path/name (default: $PLAYWRIGHT_MODULE or local pnpm cache)
  --chromium-path <path>          Chromium executable path (default: $CHROMIUM_PATH or local ms-playwright cache)
  --min-desc-len <n>              Minimum description length for pre-submit validation (default: ${DEFAULT_MIN_DESC_LEN})
  -h, --help                      Show this help message and exit 0

Exit codes:
  0  Success (dry-run complete or submission accepted + official-form.json written)
  1  Unexpected runtime or validation error
  2  CLI argument usage error
  3  CAPTCHA challenge or login redirect detected (immediate abort; never bypassed)
  4  Submission rejected or non-zero platform response code
`;

function createError(message, exitCode = EXIT_CODES.FATAL) {
  const err = new Error(message);
  err.exitCode = exitCode;
  return err;
}

function defaultHomePath(subpath, env = process.env) {
  const home = (env && env.HOME) || os.homedir();
  return path.join(home, subpath);
}

function escapeRegExp(text) {
  return String(text).replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
}

function splitFirstColon(str) {
  const idx = str.search(/[：:]/);
  if (idx === -1) return [str];
  return [str.slice(0, idx), str.slice(idx + 1)];
}

function pad2(n) {
  return String(n).padStart(2, '0');
}

function pad4(n) {
  return String(n).padStart(4, '0');
}

function daysInMonth(year, month) {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

function normalizeProxy(value) {
  if (value === null || value === undefined) return null;
  const trimmed = String(value).trim();
  if (!trimmed || /^(none|off|false)$/i.test(trimmed)) return null;
  return trimmed;
}

function sanitizeTopicName(value) {
  if (value === null || value === undefined) return null;
  let cleaned = String(value).trim();
  if (!cleaned || /^(none|off|false)$/i.test(cleaned)) return null;
  cleaned = cleaned.replace(/^#+|#+$/g, '').trim();
  cleaned = cleaned.replace(/[\r\n\t]+/g, ' ').replace(/\s+/g, ' ').trim();
  if (!cleaned) return null;
  // Zero-PII guard: never store handles, URLs, credentials, or raw numeric IDs as topic names.
  if (
    /@|https?:\/\/|SESSDATA|DedeUserID|bili_jct|auth_key|cookie|hdslb\.com/i.test(cleaned) ||
    /^\d{5,}$/.test(cleaned)
  ) {
    return null;
  }
  return cleaned.slice(0, MAX_TOPIC_NAME_LEN);
}

function sanitizeTopicId(value) {
  if (value === null || value === undefined || value === '' || typeof value === 'boolean') return null;
  const parsed = Number(value);
  if (!Number.isInteger(parsed) || parsed <= 0) return null;
  return parsed;
}

function normalizeTopicChipLabel(text) {
  return String(text || '')
    .replace(/^#+|#+$/g, '')
    .replace(/\s+/g, ' ')
    .trim();
}

function matchesTopicChipText(chipText, targetTopicName) {
  const target = sanitizeTopicName(targetTopicName);
  if (!target) return false;
  const raw = String(chipText || '').trim();
  if (!raw || raw.length > target.length + 36) return false;
  const targetLower = target.toLowerCase();
  const badgeSet = new Set(TOPIC_BADGE_TOKENS);

  if (normalizeTopicChipLabel(raw).toLowerCase() === targetLower) return true;

  const lines = raw
    .split(/\r?\n/)
    .map(normalizeTopicChipLabel)
    .filter(line => line && !badgeSet.has(line));

  if (lines.length > 0 && lines.length <= 3) {
    if (lines[0].toLowerCase() === targetLower) return true;
    const tokens = lines[0].split(/\s+/);
    if (tokens.length >= 2 && badgeSet.has(tokens[0])) {
      const rest = normalizeTopicChipLabel(tokens.slice(1).join(' '));
      if (rest.toLowerCase() === targetLower) return true;
    }
  }
  return false;
}

function prepareTagsForTopic(tags, topicName, options = {}) {
  const maxTotal = Number.isInteger(options.maxTotal) && options.maxTotal > 0 ? options.maxTotal : MAX_TOTAL_TAGS;
  const normalizedTopic = sanitizeTopicName(topicName);
  const topicSelected =
    options.topicSelected !== undefined ? Boolean(options.topicSelected) : Boolean(normalizedTopic);
  const preExistingTopicTags = Array.isArray(options.preExistingTopicTags)
    ? [...new Set(options.preExistingTopicTags.map(t => String(t || '').trim()).filter(Boolean))]
    : [];

  const uniqueTags = [];
  for (const raw of Array.isArray(tags) ? tags : []) {
    const t = String(raw || '').trim();
    if (t && !uniqueTags.includes(t)) {
      uniqueTags.push(t);
    }
  }

  if (!topicSelected || !normalizedTopic) {
    return {
      plainTags: uniqueTags.slice(0, maxTotal),
      trimmedTags: uniqueTags.slice(maxTotal),
      reservedSlots: 0,
      topicTagDeduped: false,
    };
  }

  const skipSet = new Set([normalizedTopic, ...preExistingTopicTags]);
  const plainCandidates = uniqueTags.filter(t => !skipSet.has(t));
  const reservedSlots = Math.max(1, preExistingTopicTags.length);
  const maxPlain = Math.max(0, maxTotal - reservedSlots);
  return {
    plainTags: plainCandidates.slice(0, maxPlain),
    trimmedTags: plainCandidates.slice(maxPlain),
    reservedSlots,
    topicTagDeduped: plainCandidates.length < uniqueTags.length,
  };
}

function resolveTopicConfig(opts, sourceObj = {}) {
  if (opts && opts.topicDisabled) {
    return { topic_name: null, topic_id: null };
  }
  const src = sourceObj && typeof sourceObj === 'object' ? sourceObj : {};
  const sourceName = sanitizeTopicName(src.bilibili_topic_name ?? src.topic_name ?? null);
  const sourceId = sanitizeTopicId(src.bilibili_topic_id ?? src.topic_id ?? null);
  const cliName = opts && opts.topic ? sanitizeTopicName(opts.topic) : null;
  const cliId = opts && opts.topicId !== null && opts.topicId !== undefined ? sanitizeTopicId(opts.topicId) : null;

  const topicName = cliName || sourceName || null;
  let topicId = cliId;
  if (topicId === null) {
    if (!cliName || !sourceName || cliName.toLowerCase() === sourceName.toLowerCase()) {
      topicId = sourceId;
    }
  }
  return { topic_name: topicName, topic_id: topicId };
}

function parseArgs(argv, env = process.env) {
  const tokens = Array.isArray(argv) ? argv : [];
  const rawProxy =
    env && env.BILIBILI_PROXY !== undefined
      ? env.BILIBILI_PROXY
      : env && env.CONTENTFLOW_PROXY !== undefined
        ? env.CONTENTFLOW_PROXY
        : DEFAULT_PROXY;

  const opts = {
    help: false,
    mode: 'dry',
    dry: true,
    submit: false,
    skipQualityGate: false,
    metaPath: null,
    projectDir: null,
    scheduleAt: null,
    category: null,
    topic: null,
    topicId: null,
    topicDisabled: false,
    artifactsDir: null,
    proxy: normalizeProxy(rawProxy),
    storageState:
      (env && (env.BILIBILI_STORAGE_STATE || env.CONTENTFLOW_STORAGE_STATE)) ||
      defaultHomePath(DEFAULT_STORAGE_STATE_SUBPATH, env),
    playwrightModule:
      (env && (env.PLAYWRIGHT_MODULE || env.CONTENTFLOW_PLAYWRIGHT_MODULE)) ||
      defaultHomePath(DEFAULT_PLAYWRIGHT_SUBPATH, env),
    chromiumPath:
      (env && (env.CHROMIUM_PATH || env.CONTENTFLOW_CHROMIUM_PATH)) ||
      defaultHomePath(DEFAULT_CHROMIUM_SUBPATH, env),
    minDescLen: DEFAULT_MIN_DESC_LEN,
  };

  let explicitDry = false;
  let explicitSubmit = false;

  const valueFlags = new Set([
    '--meta',
    '--project',
    '--schedule-at',
    '--category',
    '--topic',
    '--topic-id',
    '--artifacts-dir',
    '--proxy',
    '--storage-state',
    '--playwright-module',
    '--chromium-path',
    '--min-desc-len',
  ]);

  for (let i = 0; i < tokens.length; i += 1) {
    const token = String(tokens[i]);
    if (token === '-h' || token === '--help') {
      opts.help = true;
      continue;
    }
    if (token === '--dry') {
      explicitDry = true;
      continue;
    }
    if (token === '--submit') {
      explicitSubmit = true;
      continue;
    }
    if (token === '--skip-quality-gate') {
      opts.skipQualityGate = true;
      continue;
    }

    let flag = token;
    let value = null;
    const eqIdx = token.indexOf('=');
    if (eqIdx !== -1 && token.startsWith('--')) {
      flag = token.slice(0, eqIdx);
      value = token.slice(eqIdx + 1);
    }

    if (!valueFlags.has(flag)) {
      throw createError(`Unknown argument: ${token}`, EXIT_CODES.USAGE);
    }

    if (value === null) {
      if (i + 1 >= tokens.length) {
        throw createError(`Missing value for ${flag}`, EXIT_CODES.USAGE);
      }
      i += 1;
      value = String(tokens[i]);
      if (value.startsWith('--') && flag !== '--proxy') {
        throw createError(`Missing value for ${flag} (got flag ${value})`, EXIT_CODES.USAGE);
      }
    }

    switch (flag) {
      case '--meta':
        opts.metaPath = value;
        break;
      case '--project':
        opts.projectDir = value;
        break;
      case '--schedule-at':
        opts.scheduleAt = value;
        break;
      case '--category':
        opts.category = value.trim() || null;
        break;
      case '--topic': {
        const trimmed = value.trim();
        if (!trimmed || /^(none|off|false)$/i.test(trimmed)) {
          opts.topic = null;
          opts.topicId = null;
          opts.topicDisabled = true;
        } else {
          const sanitized = sanitizeTopicName(trimmed);
          if (!sanitized) {
            throw createError(`Invalid --topic value: ${value}`, EXIT_CODES.USAGE);
          }
          opts.topic = sanitized;
          opts.topicDisabled = false;
        }
        break;
      }
      case '--topic-id': {
        const parsed = sanitizeTopicId(value);
        if (parsed === null) {
          throw createError(`Invalid --topic-id value: ${value}`, EXIT_CODES.USAGE);
        }
        opts.topicId = parsed;
        opts.topicDisabled = false;
        break;
      }
      case '--artifacts-dir':
        opts.artifactsDir = value.trim() || null;
        break;
      case '--proxy':
        opts.proxy = normalizeProxy(value);
        break;
      case '--storage-state':
        opts.storageState = value;
        break;
      case '--playwright-module':
        opts.playwrightModule = value;
        break;
      case '--chromium-path':
        opts.chromiumPath = value;
        break;
      case '--min-desc-len': {
        const parsed = Number(value);
        if (!Number.isInteger(parsed) || parsed < 0) {
          throw createError(`Invalid --min-desc-len value: ${value}`, EXIT_CODES.USAGE);
        }
        opts.minDescLen = parsed;
        break;
      }
      default:
        throw createError(`Unhandled flag: ${flag}`, EXIT_CODES.USAGE);
    }
  }

  if (explicitDry && explicitSubmit) {
    throw createError('Cannot pass both --dry and --submit', EXIT_CODES.USAGE);
  }
  if (explicitSubmit) {
    opts.mode = 'submit';
    opts.submit = true;
    opts.dry = false;
  }

  if (!opts.help) {
    if (!opts.metaPath && !opts.projectDir) {
      throw createError('Either --meta <json_path> or --project <dir> is required', EXIT_CODES.USAGE);
    }
    if (opts.metaPath && opts.projectDir) {
      throw createError('--meta and --project are mutually exclusive', EXIT_CODES.USAGE);
    }
    if (opts.projectDir && !opts.scheduleAt) {
      throw createError('--project requires --schedule-at <YYYY-MM-DDTHH:MM:SS+08:00>', EXIT_CODES.USAGE);
    }
  }

  return opts;
}

function resolveBilibiliTid(categoryStr) {
  if (!categoryStr) return DEFAULT_BILIBILI_TID;
  const text = String(categoryStr);
  const primaryStr = text.replace(/[(\uFF08]\s*或[^)\uFF09]*[)\uFF09]/g, '').trim();

  for (const target of [primaryStr, text]) {
    const matches = [];
    for (const [keyName, mappedTid] of Object.entries(BILIBILI_TID_MAP)) {
      const pos = target.indexOf(keyName);
      if (pos !== -1) {
        matches.push([pos, -keyName.length, mappedTid]);
      }
    }
    if (matches.length > 0) {
      matches.sort((a, b) => a[0] - b[0] || a[1] - b[1] || a[2] - b[2]);
      return matches[0][2];
    }
  }

  const explicitTid = text.match(/\btid\s*=\s*(\d+)\b/i);
  if (explicitTid) {
    return Number(explicitTid[1]);
  }
  return DEFAULT_BILIBILI_TID;
}

function inferWebCategory(categoryStr, briefWebCategory = null) {
  if (briefWebCategory && String(briefWebCategory).trim()) {
    return String(briefWebCategory).trim();
  }
  if (!categoryStr) return '';
  const cleaned = String(categoryStr)
    .replace(/[(\uFF08]\s*tid\s*=\s*\d+\s*[)\uFF09]/gi, '')
    .trim();
  const top = cleaned.split(/\s*(?:→|->|\/|>)\s*/)[0];
  return (top || '').trim();
}

function parseBilibiliMarkdown(mdText) {
  let title = '';
  let categoryStr = '知识 -> 计算机技术';
  let tid = DEFAULT_BILIBILI_TID;
  const descriptionLines = [];
  const tags = [];
  const pinnedCommentLines = [];

  const lines = String(mdText || '').split(/\r?\n/);
  let mode = null;

  for (const rawLine of lines) {
    const stripped = rawLine.trim();

    if (
      stripped.includes('**主选分区**') ||
      stripped.includes('**分区**') ||
      stripped.includes('**目标分区**')
    ) {
      const parts = splitFirstColon(stripped);
      if (parts.length === 2) {
        categoryStr = parts[1].trim();
        tid = resolveBilibiliTid(categoryStr);
      }
      mode = null;
      continue;
    }

    if (
      stripped.includes('**视频标题') ||
      stripped.includes('**标题') ||
      stripped.includes('**主标题')
    ) {
      const parts = splitFirstColon(stripped);
      if (parts.length === 2 && parts[1].trim()) {
        const candidate = parts[1].trim().replace(/^`+|`+$/g, '');
        if (candidate) {
          title = candidate;
          mode = null;
          continue;
        }
      }
      mode = 'title';
      continue;
    }

    if (stripped.includes('**简介') || stripped.startsWith('## 3. 简介')) {
      const parts = splitFirstColon(stripped);
      if (parts.length === 2 && parts[1].trim() && !stripped.startsWith('##')) {
        descriptionLines.push(parts[1].trim());
      }
      mode = 'description';
      continue;
    }

    if (stripped.includes('**标签')) {
      const parts = splitFirstColon(stripped);
      if (parts.length === 2 && parts[1].trim()) {
        for (const t of parts[1].split(/[,，#]+/)) {
          const cleanTag = t.trim();
          if (cleanTag) tags.push(cleanTag);
        }
      }
      mode = 'tags';
      continue;
    }

    if (stripped.includes('**置顶评论')) {
      const parts = splitFirstColon(stripped);
      if (parts.length === 2 && parts[1].trim()) {
        pinnedCommentLines.push(parts[1].trim());
      }
      mode = 'pinned_comment';
      continue;
    }

    if (
      stripped.startsWith('## ') ||
      ((stripped.startsWith('* **') || stripped.startsWith('- **')) &&
        ['description', 'tags', 'title', 'pinned_comment'].includes(mode))
    ) {
      mode = null;
      continue;
    }

    if (mode === 'title' && !title) {
      const m = stripped.match(/^(?:\d+\.\s*|-\s*|\*\s*)(.+)$/);
      if (m) {
        title = m[1].trim().replace(/\s*[(\uFF08]首选[)\uFF09]\s*$/, '').trim();
      }
    } else if (mode === 'description') {
      const cleanDescLine = rawLine.startsWith('  ') ? rawLine.slice(2) : rawLine;
      descriptionLines.push(cleanDescLine.replace(/\s+$/, ''));
    } else if (mode === 'tags') {
      if (stripped) {
        for (const t of stripped.split(/[,，#]+/)) {
          const cleanTag = t.trim();
          if (cleanTag) tags.push(cleanTag);
        }
      }
    } else if (mode === 'pinned_comment') {
      const cleanPinLine = rawLine.startsWith('  ') ? rawLine.slice(2) : rawLine;
      if (cleanPinLine.trim()) {
        pinnedCommentLines.push(cleanPinLine.replace(/\s+$/, ''));
      }
    }
  }

  const description = descriptionLines.join('\n').trim();
  const pinnedComment = pinnedCommentLines
    .join('\n')
    .trim()
    .replace(/^[“”"']+|[“”"']+$/g, '');

  return {
    title: title.slice(0, 80),
    category: categoryStr,
    tid,
    description,
    tags: tags.slice(0, 12),
    pinned_comment: pinnedComment,
  };
}

function parseScheduleAt(scheduleAt) {
  if (typeof scheduleAt !== 'string' || !scheduleAt.trim()) {
    throw createError('Schedule timestamp must be a non-empty ISO-8601 string with timezone offset');
  }
  const trimmed = scheduleAt.trim();
  const match = trimmed.match(
    /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.(\d+))?(Z|([+-])(\d{2}):(\d{2}))$/
  );
  if (!match) {
    throw createError(
      `Invalid schedule timestamp "${scheduleAt}"; expected YYYY-MM-DDTHH:MM:SS+08:00 (explicit timezone required)`
    );
  }

  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  const hour = Number(match[4]);
  const minute = Number(match[5]);
  const second = Number(match[6]);
  const frac = match[7];
  const tzToken = match[8];
  const tzSign = match[9];
  const tzHours = match[10] ? Number(match[10]) : 0;
  const tzMins = match[11] ? Number(match[11]) : 0;

  if (frac && Number(frac) !== 0) {
    throw createError(`Schedule timestamp must have whole-second precision: "${scheduleAt}"`);
  }
  if (month < 1 || month > 12) {
    throw createError(`Invalid month in schedule timestamp: "${scheduleAt}"`);
  }
  const maxDay = daysInMonth(year, month);
  if (day < 1 || day > maxDay) {
    throw createError(`Invalid day in schedule timestamp: "${scheduleAt}"`);
  }
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59 || second < 0 || second > 59) {
    throw createError(`Invalid time-of-day in schedule timestamp: "${scheduleAt}"`);
  }
  if (tzHours > 23 || tzMins > 59) {
    throw createError(`Invalid timezone offset in schedule timestamp: "${scheduleAt}"`);
  }

  const offsetMinutes = tzToken === 'Z' ? 0 : (tzSign === '+' ? 1 : -1) * (tzHours * 60 + tzMins);
  const utcMs = Date.UTC(year, month - 1, day, hour, minute, second) - offsetMinutes * 60_000;
  const cstMs = utcMs + 8 * 3600 * 1000;
  const cst = new Date(cstMs);

  const cstYear = cst.getUTCFullYear();
  const cstMonth = cst.getUTCMonth() + 1;
  const cstDay = cst.getUTCDate();
  const cstHour = cst.getUTCHours();
  const cstMinute = cst.getUTCMinutes();
  const cstSecond = cst.getUTCSeconds();

  const date = `${pad4(cstYear)}-${pad2(cstMonth)}-${pad2(cstDay)}`;
  const time = `${pad2(cstHour)}:${pad2(cstMinute)}`;

  return {
    requested_dtime: Math.floor(utcMs / 1000),
    date,
    time,
    year: cstYear,
    month: cstMonth,
    day: cstDay,
    hour: cstHour,
    minute: cstMinute,
    second: cstSecond,
    iso_cst: `${date}T${time}:${pad2(cstSecond)}+08:00`,
  };
}

function parseCalendarHeader(text) {
  const raw = String(text || '').trim();
  let match = raw.match(/(\d{4})\s*年\s*(\d{1,2})\s*月/);
  if (!match) {
    match = raw.match(/^(\d{4})\s*[-/.]\s*(\d{1,2})$/);
  }
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  if (!Number.isInteger(year) || !Number.isInteger(month) || month < 1 || month > 12) {
    return null;
  }
  return { year, month };
}

function computeMonthDelta(displayedYear, displayedMonth, targetYear, targetMonth) {
  return (targetYear - displayedYear) * 12 + (targetMonth - displayedMonth);
}

function resolveFilePath(baseDir, maybePath) {
  if (!maybePath) return '';
  return path.isAbsolute(maybePath) ? maybePath : path.resolve(baseDir, maybePath);
}

function loadMeta(opts) {
  if (opts.metaPath) {
    const metaFile = path.resolve(opts.metaPath);
    const raw = JSON.parse(fs.readFileSync(metaFile, 'utf8'));
    const metaDir = path.dirname(metaFile);
    const hasExplicitProject = Boolean(raw.project && String(raw.project).trim());
    const project = hasExplicitProject ? resolveFilePath(metaDir, String(raw.project).trim()) : metaDir;

    let sched = null;
    if (opts.scheduleAt) {
      sched = parseScheduleAt(opts.scheduleAt);
    } else if (raw.schedule_at) {
      sched = parseScheduleAt(raw.schedule_at);
    } else if (raw.date && raw.time) {
      const hhmm = String(raw.time).trim();
      const iso = `${String(raw.date).trim()}T${hhmm.length === 5 ? `${hhmm}:00` : hhmm}+08:00`;
      sched = parseScheduleAt(iso);
      if (raw.requested_dtime !== undefined && Number(raw.requested_dtime) !== sched.requested_dtime) {
        throw createError(
          `Meta requested_dtime (${raw.requested_dtime}) disagrees with date/time (${raw.date} ${raw.time} -> ${sched.requested_dtime})`
        );
      }
    } else {
      throw createError('Meta JSON must include schedule_at or date+time (or pass --schedule-at)');
    }

    const tags = Array.isArray(raw.tags)
      ? raw.tags.map(t => String(t).trim()).filter(Boolean).slice(0, 10)
      : [];

    const webCategory = opts.category || raw.web_category || inferWebCategory(raw.category);
    const topicCfg = resolveTopicConfig(opts, raw);

    const metaObj = {
      project,
      video_path: resolveFilePath(project, raw.video_path),
      cover_16x9_path: resolveFilePath(project, raw.cover_16x9_path),
      cover_4x3_path: resolveFilePath(project, raw.cover_4x3_path),
      title: String(raw.title || '').trim().slice(0, 80),
      description: String(raw.description || '').trim().slice(0, 2000),
      tags,
      tid: Number.isInteger(Number(raw.tid)) ? Number(raw.tid) : resolveBilibiliTid(raw.category || ''),
      web_category: webCategory,
      topic_name: topicCfg.topic_name,
      topic_id: topicCfg.topic_id,
      pinned_comment: String(raw.pinned_comment || '').trim(),
      requested_dtime: sched.requested_dtime,
      date: sched.date,
      time: sched.time,
      schedule_iso_cst: sched.iso_cst,
    };
    Object.defineProperty(metaObj, '_hasExplicitProject', {
      value: hasExplicitProject,
      enumerable: false,
    });
    return metaObj;
  }

  const projectDir = path.resolve(opts.projectDir);
  const briefPath = path.join(projectDir, 'brief.json');
  const bilibiliMdPath = path.join(projectDir, 'delivery', 'bilibili.md');

  if (!fs.existsSync(briefPath)) {
    throw createError(`Missing project brief.json: ${briefPath}`);
  }
  if (!fs.existsSync(bilibiliMdPath)) {
    throw createError(`Missing project delivery/bilibili.md: ${bilibiliMdPath}`);
  }

  const brief = JSON.parse(fs.readFileSync(briefPath, 'utf8'));
  const mdText = fs.readFileSync(bilibiliMdPath, 'utf8');
  const parsed = parseBilibiliMarkdown(mdText);
  const sched = parseScheduleAt(opts.scheduleAt);
  const deliverables = brief.deliverables || {};

  const videoRel = deliverables.final_video || deliverables.video || '';
  const cover16x9Rel = deliverables.cover_16x9 || deliverables.cover || '';
  const cover4x3Rel = deliverables.cover_4x3 || '';

  const webCategory =
    opts.category ||
    inferWebCategory(parsed.category || brief.category || brief.target_partition, brief.bilibili_web_category);
  const topicCfg = resolveTopicConfig(opts, brief);

  return {
    project: projectDir,
    video_path: resolveFilePath(projectDir, videoRel),
    cover_16x9_path: resolveFilePath(projectDir, cover16x9Rel),
    cover_4x3_path: resolveFilePath(projectDir, cover4x3Rel),
    title: parsed.title,
    description: parsed.description.slice(0, 2000),
    tags: parsed.tags.slice(0, 10),
    tid: parsed.tid,
    web_category: webCategory,
    topic_name: topicCfg.topic_name,
    topic_id: topicCfg.topic_id,
    pinned_comment: parsed.pinned_comment,
    requested_dtime: sched.requested_dtime,
    date: sched.date,
    time: sched.time,
    schedule_iso_cst: sched.iso_cst,
  };
}

function validateFormDump(formDump, meta, options = {}) {
  const minDescLen = options.minDescLen ?? DEFAULT_MIN_DESC_LEN;
  const expectedAiDecl = options.expectedAiDecl ?? DEFAULT_AI_DECLARATION;
  const errors = [];

  if (!formDump || typeof formDump !== 'object') {
    return { ok: false, errors: ['Form dump is missing or invalid'] };
  }
  if (!meta || typeof meta !== 'object') {
    return { ok: false, errors: ['Metadata is missing or invalid'] };
  }

  if (formDump.title !== meta.title) {
    errors.push(`Title mismatch: expected "${meta.title}", got "${formDump.title ?? ''}"`);
  }

  if (formDump.aiDecl !== expectedAiDecl) {
    errors.push(`AI declaration mismatch: expected "${expectedAiDecl}", got "${formDump.aiDecl ?? ''}"`);
  }

  if (!meta.web_category || formDump.category !== meta.web_category) {
    errors.push(`Category mismatch: expected "${meta.web_category ?? ''}", got "${formDump.category ?? ''}"`);
  }

  const expectedTags = Array.isArray(meta.tags) ? meta.tags : [];
  const actualTags = Array.isArray(formDump.tagsText) ? formDump.tagsText : [];
  const topicSelected = Boolean(options.topicSelected ?? formDump.topicSelected ?? false);
  const activeTopicName = sanitizeTopicName(formDump.topicName ?? meta.topic_name);
  const hasExplicitInserted = Array.isArray(formDump.topicInsertedTags);
  const insertedTopicTags = hasExplicitInserted
    ? [...new Set(formDump.topicInsertedTags.map(t => String(t || '').trim()).filter(Boolean))]
    : [];

  if (topicSelected && activeTopicName) {
    const tagPlan = prepareTagsForTopic(expectedTags, activeTopicName, {
      topicSelected: true,
      preExistingTopicTags: insertedTopicTags,
    });
    const requiredTags = tagPlan.plainTags;
    const allowedTags = new Set([...requiredTags, activeTopicName, ...insertedTopicTags]);
    const missingTags = requiredTags.filter(t => !actualTags.includes(t));
    const extraTags = actualTags.filter(t => !allowedTags.has(t));
    if (
      actualTags.length === 0 ||
      actualTags.length > MAX_TOTAL_TAGS ||
      missingTags.length > 0 ||
      extraTags.length > 0
    ) {
      errors.push(
        `Tags mismatch (topic=${activeTopicName}): missing=${JSON.stringify(missingTags)} extra=${JSON.stringify(extraTags)} actualCount=${actualTags.length} expectedPlainCount=${tagPlan.plainTags.length}`
      );
    }
  } else {
    const missingTags = expectedTags.filter(t => !actualTags.includes(t));
    const extraTags = actualTags.filter(t => !expectedTags.includes(t));
    if (
      expectedTags.length === 0 ||
      missingTags.length > 0 ||
      extraTags.length > 0 ||
      actualTags.length !== expectedTags.length
    ) {
      errors.push(
        `Tags mismatch: missing=${JSON.stringify(missingTags)} extra=${JSON.stringify(extraTags)} actualCount=${actualTags.length} expectedCount=${expectedTags.length}`
      );
    }
  }

  const dateVals = Array.isArray(formDump.dateVal)
    ? formDump.dateVal
    : formDump.dateVal
      ? [String(formDump.dateVal)]
      : [];
  if (!meta.date || !dateVals.includes(meta.date)) {
    errors.push(`Date mismatch: expected "${meta.date ?? ''}", got ${JSON.stringify(dateVals)}`);
  }

  const timeVals = Array.isArray(formDump.timeVal)
    ? formDump.timeVal
    : formDump.timeVal
      ? [String(formDump.timeVal)]
      : [];
  if (!meta.time || !timeVals.includes(meta.time)) {
    errors.push(`Time mismatch: expected "${meta.time ?? ''}", got ${JSON.stringify(timeVals)}`);
  }

  const descLen = Number(formDump.descLen ?? 0);
  if (!Number.isFinite(descLen) || descLen < minDescLen) {
    errors.push(`Description too short: ${descLen} < ${minDescLen}`);
  }

  return { ok: errors.length === 0, errors };
}

function buildSanitizedReceipt(meta, addRequestPayload, addResponseResult, topicSelection = null) {
  if (!addResponseResult || addResponseResult.http !== 200 || addResponseResult.json?.code !== 0) {
    throw createError('Cannot build accepted receipt from non-accepted platform response', EXIT_CODES.SUBMIT_REJECTED);
  }

  const data = addResponseResult.json?.data || {};
  const aid = Number(data.aid);
  const bvid = typeof data.bvid === 'string' ? data.bvid.trim() : '';
  if (!Number.isInteger(aid) || aid <= 0 || !/^BV[0-9A-Za-z]+$/.test(bvid)) {
    throw createError('Accepted response missing valid aid or bvid', EXIT_CODES.SUBMIT_REJECTED);
  }

  const req = addRequestPayload && typeof addRequestPayload === 'object' ? addRequestPayload : {};
  const rawHumanType2 =
    typeof req.human_type2 === 'object' && req.human_type2 !== null ? req.human_type2.id : req.human_type2;
  const parsedHumanType2 = Number(rawHumanType2);
  const humanType2 =
    rawHumanType2 !== undefined && rawHumanType2 !== null && Number.isInteger(parsedHumanType2) && parsedHumanType2 > 0
      ? parsedHumanType2
      : null;

  const rawCategory = req.tid ?? meta?.tid;
  const category = Number.isInteger(Number(rawCategory)) ? Number(rawCategory) : DEFAULT_BILIBILI_TID;

  const rawDtime = req.dtime ?? meta?.requested_dtime;
  const requestedDtime = Number.isInteger(Number(rawDtime)) ? Number(rawDtime) : Number(meta?.requested_dtime ?? 0);

  const rawNoReprint = req.no_reprint ?? 0;
  const noReprint = Number.isInteger(Number(rawNoReprint)) ? Number(rawNoReprint) : 0;

  const openElec =
    req.open_elec === undefined ||
    req.open_elec === null ||
    req.open_elec === '' ||
    typeof req.open_elec === 'boolean'
      ? null
      : Number.isInteger(Number(req.open_elec))
        ? Number(req.open_elec)
        : null;

  const reqTopicId = sanitizeTopicId(req.topic_id);
  const reqTopicName = sanitizeTopicName(req.topic_name);
  const selectedTopicId = topicSelection?.selected ? sanitizeTopicId(topicSelection.topicId) : null;
  const selectedTopicName = topicSelection?.selected ? sanitizeTopicName(topicSelection.topicName) : null;
  const metaTopicId = sanitizeTopicId(meta?.topic_id);
  const metaTopicName = sanitizeTopicName(meta?.topic_name);

  const topicId = reqTopicId ?? selectedTopicId ?? null;
  let topicName = reqTopicName;
  if (!topicName) {
    if (selectedTopicName) {
      topicName = selectedTopicName;
    } else if (topicId !== null && metaTopicName && (metaTopicId === null || metaTopicId === topicId)) {
      topicName = metaTopicName;
    }
  }

  // Strict allowlist: zero cookies, zero UIDs/unames, zero signed URLs, zero raw free-text fields.
  return {
    requested_dtime: requestedDtime,
    category,
    human_type2: humanType2,
    topic_id: topicId,
    topic_name: topicName,
    flags: {
      title: Boolean(meta?.title && req.title === meta.title),
      desc: Boolean(typeof req.desc === 'string' && req.desc.includes('GB 45438-2025')),
      tags: Boolean(typeof req.tag === 'string' && req.tag.trim().length > 0),
      time: Number(req.dtime) === Number(meta?.requested_dtime),
      category: humanType2 !== null || Number.isInteger(category),
      ai: Boolean(req.creation_statement),
      noncommercial: noReprint === 0,
      video: Array.isArray(req.videos) && req.videos.length > 0,
      cover: Boolean(req.cover && req.cover43),
    },
    no_reprint: noReprint,
    open_elec: openElec,
    status: 'accepted',
    http: Number(addResponseResult.http),
    code: Number(addResponseResult.json.code),
    aid,
    bvid,
  };
}

function detectLoginRedirect(url) {
  return /passport\.bilibili\.com/i.test(String(url || ''));
}

function classifySecurityGate({ url = '', hasCaptcha = false } = {}) {
  if (detectLoginRedirect(url)) {
    return {
      blocked: true,
      kind: 'login_redirect',
      exitCode: EXIT_CODES.CAPTCHA_OR_LOGIN,
      message: 'LOGIN_REDIRECT_DETECTED',
    };
  }
  if (hasCaptcha) {
    return {
      blocked: true,
      kind: 'captcha',
      exitCode: EXIT_CODES.CAPTCHA_OR_LOGIN,
      message: 'CAPTCHA_CHALLENGE_DETECTED',
    };
  }
  return {
    blocked: false,
    kind: null,
    exitCode: EXIT_CODES.OK,
    message: null,
  };
}

function writeReceiptAtomic(receiptPath, receipt) {
  const dir = path.dirname(receiptPath);
  fs.mkdirSync(dir, { recursive: true });
  const tmpPath = `${receiptPath}.tmp.${process.pid}`;
  const fd = fs.openSync(tmpPath, 'w', 0o600);
  try {
    fs.writeFileSync(fd, JSON.stringify(receipt, null, 2) + '\n', 'utf8');
    fs.fsyncSync(fd);
  } finally {
    fs.closeSync(fd);
  }
  fs.chmodSync(tmpPath, 0o600);
  fs.renameSync(tmpPath, receiptPath);
  return receiptPath;
}

function resolvePlaywrightModuleSpecifier(specifier) {
  if (!specifier) return specifier;
  if (path.isAbsolute(specifier)) return specifier;
  if (specifier.startsWith('./') || specifier.startsWith('../') || fs.existsSync(path.resolve(specifier))) {
    return path.resolve(specifier);
  }
  return specifier;
}

function loadPlaywright(modulePath) {
  const resolved = resolvePlaywrightModuleSpecifier(modulePath);
  try {
    return require(resolved);
  } catch (primaryErr) {
    for (const fallback of ['playwright-core', 'playwright']) {
      try {
        return require(fallback);
      } catch {
        // continue to next candidate
      }
    }
    throw createError(`Unable to load Playwright module "${modulePath}": ${primaryErr.message}`);
  }
}

async function maybeScreenshot(page, artifactsDir, filename, options = {}) {
  if (!artifactsDir) return;
  fs.mkdirSync(artifactsDir, { recursive: true });
  await page.screenshot({ path: path.join(artifactsDir, filename), ...options }).catch(() => {});
}

async function hasVisibleCaptcha(page) {
  return await page
    .evaluate(selectors => {
      return [...document.querySelectorAll(selectors)].some(el => {
        const style = typeof getComputedStyle === 'function' ? getComputedStyle(el) : null;
        if (style && (style.display === 'none' || style.visibility === 'hidden')) return false;
        const rect = el.getBoundingClientRect ? el.getBoundingClientRect() : { width: 1, height: 1 };
        return rect.width > 0 || rect.height > 0 || !style;
      });
    }, CAPTCHA_SELECTORS)
    .catch(() => false);
}

async function abortIfSecurityGate(page, browser, artifactsDir, shotName) {
  const hasCaptcha = await hasVisibleCaptcha(page);
  const gate = classifySecurityGate({ url: page.url(), hasCaptcha });
  if (!gate.blocked) return false;

  await maybeScreenshot(page, artifactsDir, shotName || `${gate.kind}.png`);
  console.error(gate.message);
  await browser.close().catch(() => {});
  process.exit(gate.exitCode);
  return true;
}

async function dismissKnowModal(page) {
  for (let pass = 0; pass < 4; pass += 1) {
    const btns = await page.getByText('知道了', { exact: true }).all();
    let clicked = false;
    for (const btn of btns) {
      if (await btn.isVisible().catch(() => false)) {
        await btn.click({ force: true, timeout: 2500 }).catch(() => {});
        clicked = true;
        await page.waitForTimeout(400);
      }
    }
    if (!clicked) break;
  }
}

async function pickCalendarDate(page, targetDate) {
  const [targetYear, targetMonth, targetDay] = String(targetDate).split('-').map(Number);
  const datePicker = page.locator('.d-time-date-picker-wrp').getByText(/^\d{4}-\d{2}-\d{2}$/).first();
  await datePicker.click({ force: true });
  await page.waitForTimeout(500);

  for (let step = 0; step < 18; step += 1) {
    const navResult = await page.evaluate(
      ({ yr, mo }) => {
        const hdr = [...document.querySelectorAll('*')].find(
          el =>
            el.getBoundingClientRect().width > 0 &&
            el.children.length === 0 &&
            /(\d{4})\s*年\s*(\d{1,2})\s*月/.test((el.textContent || '').trim())
        );
        if (!hdr) return { status: 'NO_CAL_HDR' };
        const m = (hdr.textContent || '').trim().match(/(\d{4})\s*年\s*(\d{1,2})\s*月/);
        const dispYear = Number(m[1]);
        const dispMonth = Number(m[2]);
        const delta = (yr - dispYear) * 12 + (mo - dispMonth);
        if (delta === 0) {
          return { status: 'MATCHED', dispYear, dispMonth };
        }

        const goNext = delta > 0;
        const hdrRect = hdr.getBoundingClientRect();
        let container = hdr.parentElement;
        for (let depth = 0; depth < 3 && container; depth += 1) {
          const candidates = [...container.querySelectorAll('button, span, i, a, div')].filter(el => {
            if (el === hdr || el.contains(hdr) || hdr.contains(el)) return false;
            const rect = el.getBoundingClientRect();
            if (rect.width <= 0 || rect.height <= 0 || rect.width > 80 || rect.height > 60) return false;
            return Math.abs(rect.top + rect.height / 2 - (hdrRect.top + hdrRect.height / 2)) < 40;
          });

          const textPattern = goNext ? /^[>›→]$/ : /^[<‹←]$/;
          const classPattern = goNext ? /next|right/i : /prev|left/i;
          const excludePattern = /year|double|«|»|<<|>>/i;

          const directMatch = candidates.find(el => {
            const txt = (el.textContent || '').trim();
            const cls = `${el.className || ''} ${el.getAttribute('aria-label') || ''}`;
            if (excludePattern.test(txt) || excludePattern.test(cls)) return false;
            return textPattern.test(txt) || classPattern.test(cls);
          });
          if (directMatch) {
            directMatch.click();
            return { status: goNext ? 'CLICKED_NEXT' : 'CLICKED_PREV', dispYear, dispMonth };
          }

          const sideCandidates = candidates
            .filter(el => {
              const rect = el.getBoundingClientRect();
              return goNext ? rect.left >= hdrRect.right - 2 : rect.right <= hdrRect.left + 2;
            })
            .sort((a, b) => {
              const ra = a.getBoundingClientRect();
              const rb = b.getBoundingClientRect();
              return goNext ? ra.left - rb.left : rb.right - ra.right;
            });

          if (sideCandidates.length > 0) {
            sideCandidates[0].click();
            return { status: goNext ? 'CLICKED_NEXT_POS' : 'CLICKED_PREV_POS', dispYear, dispMonth };
          }

          container = container.parentElement;
        }
        return { status: 'NO_MONTH_BTN', dispYear, dispMonth };
      },
      { yr: targetYear, mo: targetMonth }
    );

    if (navResult.status === 'MATCHED') break;
    console.log('DATE_MONTH_NAV:', JSON.stringify(navResult));
    if (navResult.status === 'NO_CAL_HDR' || navResult.status === 'NO_MONTH_BTN') break;
    await page.waitForTimeout(350);
  }

  const dayPicked = await page.evaluate(
    ({ yr, mo, dayStr }) => {
      const hdr = [...document.querySelectorAll('*')].find(el => {
        if (el.getBoundingClientRect().width <= 0 || el.children.length !== 0) return false;
        const m = (el.textContent || '').trim().match(/(\d{4})\s*年\s*(\d{1,2})\s*月/);
        return Boolean(m && Number(m[1]) === yr && Number(m[2]) === mo);
      });
      if (!hdr) return `NO_CAL_HDR_${yr}_${mo}`;
      let root = hdr.parentElement;
      for (let i = 0; i < 4 && root; i += 1) {
        const cells = [...root.querySelectorAll('*')].filter(el => {
          if (el.getBoundingClientRect().width <= 0 || el.children.length !== 0) return false;
          if ((el.textContent || '').trim() !== dayStr) return false;
          const bad = el.closest('[class*="disabled"], [class*="prev"], [class*="next"], [class*="outside"]');
          return !bad && getComputedStyle(el).color !== 'rgb(204, 204, 204)';
        });
        if (cells.length) {
          cells[0].click();
          return `CLICKED_DAY_${dayStr}_OF_${cells.length}`;
        }
        root = root.parentElement;
      }
      return `NO_DAY_CELL_${dayStr}`;
    },
    { yr: targetYear, mo: targetMonth, dayStr: String(targetDay) }
  );

  console.log('DATE_PICK:', dayPicked);
  await page.waitForTimeout(500);
}

async function selectActivityTopic(page, meta, getCurrentTags, artifactsDir = null) {
  const requestedName = sanitizeTopicName(meta?.topic_name);
  const requestedId = sanitizeTopicId(meta?.topic_id);
  if (!requestedName && requestedId === null) {
    return {
      requestedName: null,
      requestedId: null,
      selected: false,
      topicName: null,
      topicId: null,
      method: 'none',
      insertedTags: [],
      reason: 'no_topic_requested',
    };
  }

  const tagsBefore = typeof getCurrentTags === 'function' ? await getCurrentTags().catch(() => []) : [];
  const wait = ms => (typeof page.waitForTimeout === 'function' ? page.waitForTimeout(ms) : Promise.resolve());

  const tryClickChipInDom = async (scopeMode = 'row') => {
    return await page
      .evaluate(
        ({ targetName, targetId, mode, badges }) => {
          const badgeTokens = new Set(badges);
          const norm = s =>
            String(s || '')
              .replace(/^#+|#+$/g, '')
              .replace(/\s+/g, ' ')
              .trim();
          const matchesName = text => {
            if (!targetName) return false;
            const raw = String(text || '').trim();
            if (!raw || raw.length > targetName.length + 36) return false;
            const targetLower = targetName.toLowerCase();
            if (norm(raw).toLowerCase() === targetLower) return true;
            const lines = raw
              .split(/\r?\n/)
              .map(norm)
              .filter(line => line && !badgeTokens.has(line));
            if (lines.length > 0 && lines.length <= 3) {
              if (lines[0].toLowerCase() === targetLower) return true;
              const parts = lines[0].split(/\s+/);
              if (parts.length >= 2 && badgeTokens.has(parts[0])) {
                if (norm(parts.slice(1).join(' ')).toLowerCase() === targetLower) return true;
              }
            }
            return false;
          };
          const matchesId = el => {
            if (targetId === null || targetId === undefined) return false;
            const idStr = String(targetId);
            return (
              el.getAttribute('data-topic-id') === idStr ||
              el.getAttribute('data-id') === idStr ||
              el.getAttribute('topic-id') === idStr
            );
          };

          const containers = [];
          if (mode === 'row') {
            const topicLabels = [...document.querySelectorAll('*')].filter(el => {
              const rect = el.getBoundingClientRect ? el.getBoundingClientRect() : { width: 0, height: 0 };
              if (rect.width <= 0 || rect.height <= 0 || el.children.length > 2) return false;
              const txt = (el.innerText || el.textContent || '').trim();
              return /^参与话题$/.test(txt) || /^话题$/.test(txt);
            });
            for (const lbl of topicLabels) {
              let cur = lbl.parentElement;
              for (let depth = 0; depth < 4 && cur; depth += 1) {
                const r = cur.getBoundingClientRect();
                if (r.width >= 300 && r.height > 0 && r.height <= 650) {
                  containers.push(cur);
                  break;
                }
                cur = cur.parentElement;
              }
            }
            for (const el of document.querySelectorAll(
              '.topic-wrp, .topic-container, .video-topic, .tag-topic-wrp, [class*="topic-box"], [class*="topic-list"]'
            )) {
              const r = el.getBoundingClientRect();
              if (r.width > 0 && r.height > 0 && !containers.includes(el)) {
                containers.push(el);
              }
            }
            if (!containers.length) {
              return { found: false, hasRow: false };
            }
          } else {
            for (const el of document.querySelectorAll(
              '[class*="topic"][class*="drop"], [class*="topic"][class*="modal"], [class*="topic"][class*="popover"], [class*="topic"][class*="list"], [class*="topic"][class*="search"], .bcc-popover, .v-popover'
            )) {
              const r = el.getBoundingClientRect();
              if (r.width > 0 && r.height > 0) {
                containers.push(el);
              }
            }
            if (!containers.length) {
              return { found: false, hasRow: false };
            }
          }

          const candidates = [];
          const seen = new Set();
          for (const root of containers) {
            const nodes = [root, ...root.querySelectorAll('button, a, li, span, div, p')];
            for (const el of nodes) {
              if (seen.has(el)) continue;
              seen.add(el);
              const rect = el.getBoundingClientRect();
              if (rect.width <= 0 || rect.height <= 0 || rect.width > 480 || rect.height > 110) continue;
              const txt = (el.innerText || el.textContent || '').trim();
              const idHit = matchesId(el);
              const nameHit = matchesName(txt);
              if (!idHit && !nameHit) continue;
              const cls = String(el.className || '');
              const parentCls = String(el.parentElement?.className || '');
              const isActive =
                /(?:^|[\s_-])(active|selected|checked)(?:$|[\s_-])/i.test(`${cls} ${parentCls}`) ||
                el.getAttribute('aria-selected') === 'true' ||
                el.getAttribute('aria-pressed') === 'true';
              const domTopicId =
                el.getAttribute('data-topic-id') || el.getAttribute('data-id') || el.getAttribute('topic-id') || null;
              candidates.push({
                el,
                idHit,
                domTopicId,
                area: rect.width * rect.height,
                childCount: el.children.length,
                isActive,
                matchedText: norm(txt.split(/\r?\n/)[0] || txt).slice(0, 40),
              });
            }
          }

          if (!candidates.length) {
            return { found: false, hasRow: true };
          }

          candidates.sort((a, b) => Number(b.idHit) - Number(a.idHit) || a.childCount - b.childCount || a.area - b.area);
          const best = candidates[0];
          if (best.isActive) {
            return {
              found: true,
              alreadyActive: true,
              clicked: false,
              matchedText: best.matchedText,
              domTopicId: best.domTopicId,
              idHit: best.idHit,
            };
          }
          best.el.scrollIntoView?.({ block: 'center', inline: 'nearest' });
          best.el.click();
          return {
            found: true,
            alreadyActive: false,
            clicked: true,
            matchedText: best.matchedText,
            domTopicId: best.domTopicId,
            idHit: best.idHit,
          };
        },
        { targetName: requestedName, targetId: requestedId, mode: scopeMode, badges: TOPIC_BADGE_TOKENS }
      )
      .catch(() => ({ found: false, hasRow: false }));
  };

  let clickRes = await tryClickChipInDom('row');
  let method = 'row_chip';

  if (!clickRes.found && requestedName) {
    const searchOpened = await page
      .evaluate(() => {
        const trigger = [...document.querySelectorAll('button, span, a, div')].find(el => {
          const r = el.getBoundingClientRect();
          if (r.width <= 0 || r.height <= 0 || el.children.length > 2) return false;
          const txt = (el.innerText || el.textContent || '').trim();
          return /^(搜索更多话题|更多话题|参与更多话题|搜索话题)$/.test(txt);
        });
        if (trigger) {
          trigger.scrollIntoView?.({ block: 'center' });
          trigger.click();
          return true;
        }
        return false;
      })
      .catch(() => false);

    if (searchOpened) {
      await wait(600);
      clickRes = await tryClickChipInDom('dropdown');
      if (clickRes.found) method = 'expanded_list';
    }

    if (!clickRes.found && typeof page.locator === 'function') {
      const topicSearchInput = page
        .locator('input[placeholder*="搜索话题"], input[placeholder*="话题名称"], input[placeholder*="参与话题"]')
        .first();
      if (await topicSearchInput.isVisible().catch(() => false)) {
        await topicSearchInput.click({ force: true }).catch(() => {});
        await topicSearchInput.fill(requestedName).catch(() => {});
        await wait(900);
        clickRes = await tryClickChipInDom('dropdown');
        if (clickRes.found) {
          method = 'search_dropdown';
        } else {
          await topicSearchInput.fill('').catch(() => {});
          await page.keyboard?.press?.('Escape').catch(() => {});
          await wait(300);
        }
      } else if (searchOpened) {
        await page.keyboard?.press?.('Escape').catch(() => {});
        await wait(300);
      }
    }
  }

  if (!clickRes.found) {
    return {
      requestedName,
      requestedId,
      selected: false,
      topicName: null,
      topicId: null,
      method: 'none',
      insertedTags: [],
      reason: clickRes.hasRow ? 'topic_chip_not_available' : 'topic_row_not_found',
    };
  }

  await wait(700);
  await maybeScreenshot(page, artifactsDir, 'topic_selected.png');

  const toastError = await page
    .evaluate(() => {
      const toasts = [...document.querySelectorAll('[class*="toast"], [class*="message"], .bcc-toast')]
        .map(e => (e.innerText || '').trim())
        .filter(Boolean);
      const bad = toasts.find(t => /无法|不可|不允许|仅限|已满|最多|失败|不支持|超出/.test(t));
      return bad || null;
    })
    .catch(() => null);

  const tagsAfter = typeof getCurrentTags === 'function' ? await getCurrentTags().catch(() => []) : [];
  const insertedTags = tagsAfter.filter(t => !tagsBefore.includes(t));

  if (toastError && insertedTags.length === 0 && !clickRes.alreadyActive) {
    return {
      requestedName,
      requestedId,
      selected: false,
      topicName: null,
      topicId: null,
      method,
      insertedTags: [],
      reason: 'topic_rejected_by_toast',
    };
  }

  const resolvedName = sanitizeTopicName(requestedName || clickRes.matchedText);
  const resolvedId = requestedId ?? sanitizeTopicId(clickRes.domTopicId);
  return {
    requestedName,
    requestedId,
    selected: true,
    topicName: resolvedName,
    topicId: resolvedId,
    method: clickRes.alreadyActive ? 'already_selected' : method,
    insertedTags,
    reason: null,
  };
}

const QUALITY_GATE_FRESHNESS_TOLERANCE_MS = 10000;

function parseEvaluatedAtMs(rawVal) {
  if (rawVal === undefined || rawVal === null || rawVal === '') {
    return null;
  }
  if (typeof rawVal === 'number' && Number.isFinite(rawVal)) {
    return rawVal < 1e12 ? rawVal * 1000 : rawVal;
  }
  if (typeof rawVal === 'string') {
    const trimmed = rawVal.trim();
    if (!trimmed) return null;
    const parsed = Date.parse(trimmed);
    return Number.isFinite(parsed) ? parsed : Number.NaN;
  }
  return Number.NaN;
}

function resolveQualityGatePath(opts, meta) {
  if (!opts) return null;
  const projectDir =
    meta && meta.project
      ? path.resolve(meta.project)
      : opts.projectDir
        ? path.resolve(opts.projectDir)
        : null;
  if (opts.projectDir && projectDir) {
    return path.join(projectDir, 'output', 'quality_check.json');
  }
  if (opts.metaPath) {
    const metaDir = path.dirname(path.resolve(opts.metaPath));
    const hasExplicitProject = Boolean(meta && meta._hasExplicitProject);
    const metaProjectDiffers = Boolean(projectDir && projectDir !== metaDir);
    if (projectDir && (hasExplicitProject || metaProjectDiffers)) {
      return path.join(projectDir, 'output', 'quality_check.json');
    }
    const siblingQc = path.join(metaDir, 'output', 'quality_check.json');
    if (fs.existsSync(siblingQc) || fs.existsSync(path.join(metaDir, 'brief.json'))) {
      return siblingQc;
    }
  }
  return null;
}

function checkProjectQualityGate(opts, meta) {
  const qcPath = resolveQualityGatePath(opts, meta);
  if (!qcPath) {
    return { checked: false, passed: true, warning: null };
  }
  if (opts.submit && opts.skipQualityGate) {
    const warning = 'QUALITY_GATE_SKIPPED: --skip-quality-gate explicitly bypassed quality_check.json';
    console.warn(warning);
    return { checked: false, passed: true, warning };
  }

  let failureReason = null;
  if (!fs.existsSync(qcPath)) {
    failureReason = `Missing quality gate report: ${qcPath}`;
  } else {
    try {
      const qc = JSON.parse(fs.readFileSync(qcPath, 'utf8'));
      const isObj = Boolean(qc && typeof qc === 'object' && !Array.isArray(qc));
      const score =
        isObj && typeof qc.total_score === 'number' && Number.isFinite(qc.total_score) ? qc.total_score : null;
      const blockersValid = isObj && Array.isArray(qc.blockers);
      const blockersCount = blockersValid ? qc.blockers.length : null;
      const strictPassed =
        isObj && qc.passed === true && score !== null && score >= 90 && blockersValid && blockersCount === 0;
      if (!strictPassed) {
        const blockersDesc = blockersValid
          ? String(blockersCount)
          : `invalid(${qc && typeof qc === 'object' ? typeof qc.blockers : typeof qc})`;
        failureReason =
          `Quality gate did not pass (${qcPath}: passed=${String(isObj ? qc.passed : undefined)}, ` +
          `total_score=${score ?? 'null'}, blockers=${blockersDesc})`;
      } else if (qc.evaluated_at !== undefined && qc.evaluated_at !== null && qc.evaluated_at !== '') {
        const evaluatedAtMs = parseEvaluatedAtMs(qc.evaluated_at);
        if (!Number.isFinite(evaluatedAtMs)) {
          failureReason = `Invalid quality gate evaluated_at timestamp (${qcPath}): ${String(qc.evaluated_at)}`;
        } else {
          const mediaFiles = [
            ['video_path', meta && meta.video_path],
            ['cover_16x9_path', meta && meta.cover_16x9_path],
            ['cover_4x3_path', meta && meta.cover_4x3_path],
          ];
          for (const [label, filePath] of mediaFiles) {
            if (!filePath || !fs.existsSync(filePath)) continue;
            const mtimeMs = fs.statSync(filePath).mtimeMs;
            if (mtimeMs > evaluatedAtMs + QUALITY_GATE_FRESHNESS_TOLERANCE_MS) {
              failureReason =
                `Stale quality gate report (${qcPath}): ${label} modified after evaluated_at ` +
                `(mtime=${new Date(mtimeMs).toISOString()}, evaluated_at=${new Date(evaluatedAtMs).toISOString()})`;
              break;
            }
          }
        }
      }
    } catch (err) {
      failureReason = `Invalid quality gate JSON (${qcPath}): ${err.message}`;
    }
  }

  if (!failureReason) {
    return { checked: true, passed: true, warning: null };
  }
  const projectLabel = path.basename((meta && meta.project) || path.dirname(path.dirname(qcPath)) || 'project');
  if (opts.submit) {
    throw createError(
      `${failureReason}. Run "./.venv/bin/python cli.py quality-check --project ${projectLabel}" first (or pass --skip-quality-gate to bypass).`
    );
  }
  const warning = `QUALITY_GATE_WARNING (--dry): ${failureReason}`;
  console.warn(warning);
  return { checked: true, passed: false, warning };
}

function assertLocalInputs(opts, meta) {
  const requiredFiles = [
    ['storageState', opts.storageState],
    ['video_path', meta.video_path],
    ['cover_16x9_path', meta.cover_16x9_path],
    ['cover_4x3_path', meta.cover_4x3_path],
  ];
  for (const [label, filePath] of requiredFiles) {
    if (!filePath || !fs.existsSync(filePath)) {
      throw createError(`Missing required ${label} file: ${filePath || '<empty>'}`);
    }
  }
  if (!meta.title) throw createError('Submission title is empty');
  if (!meta.web_category) throw createError('Submission web_category is empty (pass --category or set brief.json bilibili_web_category)');
  if (!Array.isArray(meta.tags) || meta.tags.length === 0) throw createError('Submission tags are empty');

  checkProjectQualityGate(opts, meta);

  const receiptPath = path.join(meta.project, 'output', 'creator-reconciliation', 'official-form.json');
  if (opts.submit && fs.existsSync(receiptPath)) {
    try {
      const prior = JSON.parse(fs.readFileSync(receiptPath, 'utf8'));
      if (prior && prior.status === 'accepted' && prior.bvid) {
        throw createError(
          `Existing accepted official-form.json found (${prior.bvid}); refusing duplicate --submit. Use readback verification instead.`
        );
      }
    } catch (err) {
      if (err.message && err.message.includes('Existing accepted official-form.json')) {
        throw err;
      }
    }
  }
}

async function runSubmission(opts, meta) {
  assertLocalInputs(opts, meta);

  const { chromium } = loadPlaywright(opts.playwrightModule);
  const launchOpts = { headless: true };
  if (opts.chromiumPath) launchOpts.executablePath = opts.chromiumPath;
  if (opts.proxy) launchOpts.proxy = { server: opts.proxy };

  const browser = await chromium.launch(launchOpts);
  let page = null;
  try {
    const context = await browser.newContext({
      storageState: opts.storageState,
      timezoneId: 'Asia/Shanghai',
      viewport: { width: 1440, height: 1400 },
    });
    page = await context.newPage();
    page.setDefaultTimeout(25000);

    let addRequestPayload = null;
    let addResponseResult = null;
    page.on('request', req => {
      if (req.url().includes('/x/vu/web/add')) {
        try {
          addRequestPayload = req.postDataJSON();
        } catch {
          addRequestPayload = null;
        }
      }
    });
    page.on('response', async resp => {
      if (resp.url().includes('/x/vu/web/add')) {
        try {
          const json = await resp.json();
          addResponseResult = { http: resp.status(), json };
        } catch (err) {
          addResponseResult = { http: resp.status(), parseError: String(err) };
        }
      }
    });

    await page.goto(CREATOR_UPLOAD_URL, { waitUntil: 'domcontentloaded', timeout: 45000 });
    await abortIfSecurityGate(page, browser, opts.artifactsDir, 'login_or_captcha_entry.png');

    // Reload retry if '上传视频' SPA lags (35s -> reload -> 45s)
    const upVisible = await page
      .getByText('上传视频')
      .first()
      .waitFor({ timeout: 35000 })
      .then(() => true)
      .catch(() => false);
    if (!upVisible) {
      console.log('RETRY_RELOAD_FOR_UPLOAD_SPA');
      await page.reload({ waitUntil: 'domcontentloaded', timeout: 45000 });
      await abortIfSecurityGate(page, browser, opts.artifactsDir, 'login_or_captcha_reload.png');
      await page.getByText('上传视频').first().waitFor({ timeout: 45000 });
    }
    await page.waitForTimeout(1500);

    // 1. Upload video with .upload-area input[type="file"] fallback if '基本设置' stalls
    await page.locator('input[type="file"]').first().setInputFiles(meta.video_path);
    const basicVisible = await page
      .getByText('基本设置')
      .first()
      .waitFor({ timeout: 30000 })
      .then(() => true)
      .catch(() => false);
    if (!basicVisible) {
      await maybeScreenshot(page, opts.artifactsDir, 'drag_stuck.png');
      const dropInp = page.locator('.upload-area input[type="file"]').first();
      if (await dropInp.count()) {
        await dropInp.setInputFiles(meta.video_path);
      }
      await page.getByText('基本设置').first().waitFor({ timeout: 30000 });
    }

    // Patient 480s poll for true 100% upload completion (ignoring .v-popover tooltip)
    const uploadStart = Date.now();
    let uploadDone = false;
    let lastLog = 0;
    while (Date.now() - uploadStart < 480000) {
      await abortIfSecurityGate(page, browser, opts.artifactsDir, 'captcha_during_upload.png');
      const state = await page.evaluate(() => {
        const replaceBtn = [...document.querySelectorAll('*')].some(
          el =>
            el.getBoundingClientRect().width > 0 &&
            el.children.length === 0 &&
            (el.textContent || '').trim() === '更换视频'
        );
        const exactDone = [...document.querySelectorAll('*')].some(
          el =>
            el.getBoundingClientRect().width > 0 &&
            el.children.length === 0 &&
            !el.closest('.v-popover') &&
            (el.textContent || '').trim() === '上传完成'
        );
        const statusTexts = [...document.querySelectorAll('*')]
          .filter(
            el =>
              el.getBoundingClientRect().width > 0 &&
              el.children.length === 0 &&
              /上传中|上传完成|转码|失败|\d+%/.test((el.textContent || '').trim())
          )
          .map(el => (el.textContent || '').trim())
          .slice(0, 6);
        return { replaceBtn, exactDone, statusTexts };
      });
      if (state.replaceBtn || state.exactDone) {
        uploadDone = true;
        console.log('UPLOAD_CONFIRMED_100:', JSON.stringify(state));
        break;
      }
      const elapsedSec = Math.round((Date.now() - uploadStart) / 1000);
      if (elapsedSec - lastLog >= 15) {
        lastLog = elapsedSec;
        console.log(`UPLOAD_PROGRESS_${elapsedSec}s:`, JSON.stringify(state.statusTexts));
      }
      await page.waitForTimeout(5000);
    }
    if (!uploadDone) {
      await maybeScreenshot(page, opts.artifactsDir, 'upload_timeout.png', { fullPage: true });
      throw createError('Video upload did not reach 100% within 480s');
    }
    await page.waitForTimeout(1200);
    await dismissKnowModal(page);
    console.log('1_VIDEO_UPLOADED_100');

    // 2. Upload BOTH 4:3 and 16:9 covers via exact ratio containers + active fallback + confirm modal
    await page.getByText('添加封面').or(page.getByText('更改封面')).first().click({ force: true });
    await page.getByText('封面制作', { exact: true }).first().waitFor({ timeout: 15000 });
    await page.waitForTimeout(800);

    let inp43Count = await page.locator('.ratio_4_3 input[type="file"]').count();
    if (inp43Count === 0) {
      const uploadCoverTab = page.getByText('上传封面', { exact: true }).first();
      if (await uploadCoverTab.isVisible().catch(() => false)) {
        await uploadCoverTab.click({ force: true }).catch(() => {});
        await page.waitForTimeout(600);
      }
      inp43Count = await page.locator('.ratio_4_3 input[type="file"]').count();
    }
    if (inp43Count === 0) {
      await maybeScreenshot(page, opts.artifactsDir, 'cover_modal_before_retry.png');
      await page.getByText('添加封面').or(page.getByText('更改封面')).first().click({ force: true }).catch(() => {});
      await page.waitForTimeout(800);
      const uploadCoverTab = page.getByText('上传封面', { exact: true }).first();
      if (await uploadCoverTab.isVisible().catch(() => false)) {
        await uploadCoverTab.click({ force: true }).catch(() => {});
        await page.waitForTimeout(600);
      }
    }

    const inp43 = page.locator('.ratio_4_3 input[type="file"]').first();
    const hasRatio43 = await inp43
      .waitFor({ state: 'attached', timeout: 15000 })
      .then(() => true)
      .catch(() => false);
    if (hasRatio43) {
      await inp43.setInputFiles(meta.cover_4x3_path);
      console.log('COVER_43_UPLOADED');
    } else {
      await page.getByText('首页推荐封面（4:3）', { exact: true }).first().click({ force: true });
      await page.waitForTimeout(400);
      const activeInp43 = page.locator('.cover-upload input[type="file"]').first();
      await activeInp43.waitFor({ state: 'attached', timeout: 15000 });
      await activeInp43.setInputFiles(meta.cover_4x3_path);
      console.log('COVER_43_UPLOADED_VIA_ACTIVE');
    }
    await page.waitForTimeout(3500);

    const r169Left = await page.locator('.ratio_16_9 input[type="file"]').count();
    if (r169Left > 0) {
      await page.locator('.ratio_16_9 input[type="file"]').first().setInputFiles(meta.cover_16x9_path);
      console.log('COVER_169_UPLOADED_VIA_RATIO');
    } else {
      await page.getByText('个人空间封面（16:9）', { exact: true }).first().click({ force: true });
      await page.waitForTimeout(400);
      await page.locator('.cover-upload input[type="file"]').first().setInputFiles(meta.cover_16x9_path);
      console.log('COVER_169_UPLOADED_VIA_ACTIVE');
    }
    await page.waitForTimeout(4000);

    const emptyLeft = await page.evaluate(() => ({
      empty43: document.querySelectorAll('.ratio_4_3').length,
      empty169: document.querySelectorAll('.ratio_16_9').length,
    }));
    console.log('COVER_EMPTY_AFTER:', JSON.stringify(emptyLeft));
    await maybeScreenshot(page, opts.artifactsDir, 'cover_modal_uploaded.png', { timeout: 12000 });

    await page.getByText('完成', { exact: true }).last().click();
    await page.waitForTimeout(1200);

    // Handle secondary dual-ratio confirm modal (.videoup-confirm-modal) if shown
    for (let pass = 0; pass < 3; pass += 1) {
      const confirmVisible = await page.locator('.videoup-confirm-modal').isVisible().catch(() => false);
      if (!confirmVisible) break;
      const modalInfo = await page.evaluate(() => {
        const m = document.querySelector('.videoup-confirm-modal');
        if (!m) return null;
        const btns = [
          ...m.querySelectorAll('.modal-footer button, .modal-footer .button, .modal-footer [class*="btn"], .modal-footer > *'),
        ].map(el => ({ txt: (el.innerText || '').trim(), cls: el.className }));
        return { txt: (m.innerText || '').trim().slice(0, 200), btns };
      });
      console.log('VIDEOUP_CONFIRM_MODAL:', JSON.stringify(modalInfo));
      const okBtn = page
        .locator('.videoup-confirm-modal .modal-footer *')
        .filter({ hasText: /^(确定|确认|提交|我知道了|确认使用|保存|完成)$/ })
        .last();
      if (await okBtn.count()) {
        await okBtn.click({ force: true });
      } else {
        await page.locator('.videoup-confirm-modal .modal-footer > *').last().click({ force: true });
      }
      await page.waitForTimeout(1000);
    }
    await page.locator('.videoup-confirm-modal').waitFor({ state: 'hidden', timeout: 10000 }).catch(() => {});
    await page.getByText('封面制作', { exact: true }).first().waitFor({ state: 'hidden', timeout: 15000 }).catch(() => {});
    await page.waitForTimeout(800);
    await dismissKnowModal(page);
    console.log('2_COVERS_APPLIED');

    // 3. Title
    const titleInput = page.locator('input[placeholder="请输入稿件标题"]').first();
    await titleInput.fill(meta.title);
    console.log('3_TITLE_FILLED:', await titleInput.inputValue());

    // 4. Creation statement (* 创作声明 -> 含AI生成内容)
    await page.locator('input[placeholder*="创作声明"]').first().click();
    await page.waitForTimeout(500);
    await page.getByText(DEFAULT_AI_DECLARATION, { exact: true }).first().click();
    await page.waitForTimeout(400);
    await page.keyboard.press('Escape').catch(() => {});
    console.log('4_AI_STATEMENT_SELECTED');

    // 5. Category (* 分区 -> parameterized web_category)
    const catCtrl = page.locator('.video-human-type .select-controller').first();
    await catCtrl.click({ force: true });
    await page.waitForTimeout(700);
    await maybeScreenshot(page, opts.artifactsDir, 'category_open.png');
    const catRegex = new RegExp(`^${escapeRegExp(meta.web_category)}$`);
    const catOpt = page
      .locator('.video-human-type .drop-list-v2-item, .drop-list-v2-container .drop-list-v2-item, [class*="select-item"], li, p, div')
      .filter({ hasText: catRegex })
      .last();
    if (await catOpt.isVisible().catch(() => false)) {
      await catOpt.click({ force: true });
      await page.waitForTimeout(500);
      console.log('5_CATEGORY_SELECTED:', await catCtrl.innerText());
    } else {
      console.log('5_CATEGORY_NOT_FOUND:', meta.web_category);
    }

    // 6. Tags + optional official activity topic (clear prefilled chips -> select 参与话题 chip -> enter plain tags)
    const getCurrentTags = async () => {
      return await page.evaluate(() => {
        const inp = document.querySelector('input[placeholder="按回车键Enter创建标签"]');
        let root = inp?.parentElement;
        for (let i = 0; i < 4 && root; i += 1) {
          if ((root.innerText || '').includes('还可以添加')) break;
          root = root.parentElement;
        }
        if (!root) return [];
        const chips = [...root.querySelectorAll('.label-item-v2-2-tag, .tag-item, .label-item, [class*="tag"]')]
          .map(el => (el.innerText || '').replace(/[×xX\s]+$/g, '').trim())
          .filter(t => t && !t.includes('还可以添加') && t.length <= 20 && !t.includes('\n'));
        const prev = [...(inp?.parentElement?.parentElement?.querySelectorAll('span, div') || [])]
          .filter(el => el !== inp && el.children.length <= 2 && el.querySelector('i, svg'))
          .map(el => (el.innerText || '').replace(/[×\s]+$/g, '').trim())
          .filter(t => t && !t.includes('还可以添加') && t.length <= 20 && !t.includes('\n'));
        return [...new Set([...chips, ...prev])];
      });
    };

    for (let pass = 0; pass < 12; pass += 1) {
      const removed = await page.evaluate(() => {
        const inp = document.querySelector('input[placeholder="按回车键Enter创建标签"]');
        let root = inp?.parentElement;
        for (let i = 0; i < 4 && root; i += 1) {
          if ((root.innerText || '').includes('还可以添加')) break;
          root = root.parentElement;
        }
        if (!root) return false;
        const closeIcons = [...root.querySelectorAll('i, svg, [class*="close"]')].filter(
          el => el.getBoundingClientRect().width > 0
        );
        if (!closeIcons.length) return false;
        closeIcons[0].dispatchEvent(new MouseEvent('click', { bubbles: true }));
        return true;
      });
      if (!removed) break;
      await page.waitForTimeout(300);
    }
    await page.waitForTimeout(400);

    // 5b. Optional official activity topic selection (参与话题); never fails if unavailable on current category
    const topicSelection = await selectActivityTopic(page, meta, getCurrentTags, opts.artifactsDir);
    if (topicSelection.requestedName || topicSelection.requestedId !== null) {
      console.log(
        '5B_TOPIC_RESULT:',
        JSON.stringify({
          requested_name: topicSelection.requestedName,
          requested_id: topicSelection.requestedId,
          selected: topicSelection.selected,
          method: topicSelection.method,
          inserted_tags_count: topicSelection.insertedTags.length,
          reason: topicSelection.reason,
        })
      );
    }

    const tagPlan = prepareTagsForTopic(meta.tags, topicSelection.topicName || meta.topic_name, {
      topicSelected: topicSelection.selected,
      preExistingTopicTags: topicSelection.insertedTags,
    });
    if (tagPlan.trimmedTags.length > 0) {
      console.log(
        '6_TAGS_RESERVED_FOR_TOPIC:',
        JSON.stringify({
          reserved_slots: tagPlan.reservedSlots,
          plain_tag_count: tagPlan.plainTags.length,
          trimmed_tags: tagPlan.trimmedTags,
        })
      );
    }

    const tagInput = page.locator('input[placeholder="按回车键Enter创建标签"]').first();
    await tagInput.scrollIntoViewIfNeeded();
    for (const tag of tagPlan.plainTags) {
      let added = (await getCurrentTags()).includes(tag);
      for (let attempt = 0; attempt < 4 && !added; attempt += 1) {
        await tagInput.click({ force: true });
        await tagInput.fill('');
        await page.waitForTimeout(150);
        await tagInput.pressSequentially(tag, { delay: 50 });
        await page.waitForTimeout(350);
        await page.keyboard.press('Enter');
        for (let w = 0; w < 40; w += 1) {
          await page.waitForTimeout(200);
          if ((await getCurrentTags()).includes(tag)) {
            added = true;
            break;
          }
        }
        if (!added) {
          await tagInput.evaluate(el => {
            el.dispatchEvent(
              new KeyboardEvent('keydown', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true })
            );
            el.dispatchEvent(
              new KeyboardEvent('keypress', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true })
            );
            el.dispatchEvent(
              new KeyboardEvent('keyup', { key: 'Enter', code: 'Enter', keyCode: 13, which: 13, bubbles: true })
            );
          });
          await page.waitForTimeout(400);
          added = (await getCurrentTags()).includes(tag);
        }
        if (!added) {
          const toasts = await page.evaluate(() =>
            [...document.querySelectorAll('[class*="toast"], [class*="message"], .bcc-toast')]
              .map(e => (e.innerText || '').trim())
              .filter(Boolean)
          );
          if (toasts.length) console.log('TAG_TOAST:', tag, JSON.stringify(toasts));
        }
      }
      console.log('TAG_RESULT:', tag, added);
    }
    console.log('6_TAGS_AFTER:', JSON.stringify(await getCurrentTags()));

    // 7. Description (.ql-editor)
    const editor = page.locator('.ql-editor').first();
    await editor.click();
    await page.evaluate(desc => {
      const ed = document.querySelector('.ql-editor');
      if (ed) {
        ed.focus();
        ed.innerHTML = '';
        for (const line of desc.split('\n')) {
          const p = document.createElement('p');
          if (line === '') {
            p.innerHTML = '<br>';
          } else {
            p.textContent = line;
          }
          ed.appendChild(p);
        }
        ed.dispatchEvent(new Event('input', { bubbles: true }));
      }
    }, meta.description);
    await page.waitForTimeout(400);
    console.log('7_DESC_LEN:', await editor.evaluate(el => el.innerText.trim().length));

    // 8. Scheduled publish (parameterized YYYY-MM-DD & HH:MM in CST)
    const pickerAlreadyVisible = await page
      .locator('.d-time-date-picker-wrp')
      .isVisible()
      .catch(() => false);
    if (!pickerAlreadyVisible) {
      const sw = page.locator('.time-container .switch-container, .time-container [role="switch"]').first();
      await sw.click({ force: true });
      await page.waitForTimeout(600);
    }
    console.log('8_SCHED_TOGGLE: true');

    // Dismiss floating popover tooltip if visible
    await page.evaluate(() => {
      [...document.querySelectorAll('.v-popover')].forEach(pop => {
        if ((pop.textContent || '').includes('不需等待上传完成')) {
          const closeEl = pop.querySelector('i, svg, span:last-child, .close');
          if (closeEl) closeEl.dispatchEvent(new MouseEvent('click', { bubbles: true }));
        }
      });
    });

    await pickCalendarDate(page, meta.date);

    // Pick time HH:MM inside exact .time-picker-body-wrp left & right columns
    const timePicker = page.locator('.d-time-date-picker-wrp').getByText(/^\d{2}:\d{2}$/).first();
    await timePicker.click({ force: true });
    await page.waitForTimeout(500);
    const [hh, mm] = meta.time.split(':');
    const timePopup = page.locator('.time-picker-body-wrp').last();
    await timePopup.waitFor({ state: 'visible', timeout: 10000 });
    const cols = timePopup.locator('.time-picker-panel-select-wrp');
    const hBtn = cols
      .nth(0)
      .locator('.time-picker-panel-select-item')
      .filter({ hasText: new RegExp(`^${escapeRegExp(hh)}$`) })
      .first();
    await hBtn.scrollIntoViewIfNeeded();
    await hBtn.click();
    await page.waitForTimeout(350);
    const mBtn = cols
      .nth(1)
      .locator('.time-picker-panel-select-item')
      .filter({ hasText: new RegExp(`^${escapeRegExp(mm)}$`) })
      .first();
    await mBtn.scrollIntoViewIfNeeded();
    await mBtn.click();
    await page.waitForTimeout(400);
    await page.getByText('加入合集').first().click({ force: true }).catch(() => {});
    await page.waitForTimeout(400);

    // 9. Expand 更多设置 cleanly
    await page.getByText('更多设置').first().click({ force: true });
    await page.waitForTimeout(600);

    await maybeScreenshot(page, opts.artifactsDir, 'ready_to_submit.png', { fullPage: true, timeout: 12000 });
    const finalTags = await getCurrentTags();
    const formDump = await page.evaluate(
      ({ capturedTags, topicInfo }) => {
        const tagHint = [...document.querySelectorAll('*')]
          .find(e => e.children.length === 0 && /还可以添加\d+个标签/.test(e.textContent || ''))
          ?.textContent.trim();
        const catText = document.querySelector('.video-human-type .select-controller')?.innerText.trim();
        const dateVal = [...document.querySelectorAll('.d-time-date-picker-wrp *')]
          .filter(e => e.children.length === 0 && /^\d{4}-\d{2}-\d{2}$/.test((e.innerText || e.value || '').trim()))
          .map(e => (e.innerText || e.value || '').trim());
        const timeVal = [...document.querySelectorAll('.d-time-date-picker-wrp *')]
          .filter(e => e.children.length === 0 && /^\d{2}:\d{2}$/.test((e.innerText || e.value || '').trim()))
          .map(e => (e.innerText || e.value || '').trim());
        return {
          title: document.querySelector('input[placeholder="请输入稿件标题"]')?.value,
          aiDecl: document.querySelector('input[placeholder*="创作声明"]')?.value,
          category: catText,
          tagsText: capturedTags,
          tagHint,
          topicSelected: topicInfo.selected,
          topicName: topicInfo.topicName,
          topicId: topicInfo.topicId,
          topicInsertedTags: topicInfo.insertedTags,
          topicReason: topicInfo.reason,
          descLen: document.querySelector('.ql-editor')?.innerText.trim().length,
          dateVal,
          timeVal,
          moreCheckboxes: [...document.querySelectorAll('input[type="checkbox"], input[type="radio"]')].map(el => ({
            type: el.type,
            checked: el.checked,
            txt: (el.closest('label, .check-item, div')?.innerText || '').trim().replace(/\s+/g, ' ').slice(0, 60),
          })),
        };
      },
      {
        capturedTags: finalTags,
        topicInfo: {
          selected: topicSelection.selected,
          topicName: topicSelection.topicName,
          topicId: topicSelection.topicId,
          insertedTags: topicSelection.insertedTags,
          reason: topicSelection.reason,
        },
      }
    );
    console.log('FORM_DUMP:', JSON.stringify(formDump, null, 2));

    const validation = validateFormDump(formDump, meta, {
      minDescLen: opts.minDescLen,
      topicSelected: topicSelection.selected,
    });
    console.log('VALIDATION_RESULT:', JSON.stringify(validation));

    if (opts.mode === 'dry') {
      console.log('DRY_MODE_EXIT_BEFORE_SUBMIT');
      return;
    }

    if (!validation.ok) {
      throw createError(`Pre-submit validation failed: ${validation.errors.join('; ')}`);
    }

    await abortIfSecurityGate(page, browser, opts.artifactsDir, 'captcha_before_submit.png');

    // Real single submission!
    await page.getByText('立即投稿', { exact: true }).first().click();
    for (let i = 0; i < 30; i += 1) {
      if (addResponseResult) break;
      await abortIfSecurityGate(page, browser, opts.artifactsDir, 'captcha_after_submit_click.png');
      await page.waitForTimeout(1000);
    }

    await maybeScreenshot(page, opts.artifactsDir, 'after_submit.png', { timeout: 12000 });
    console.log(
      'SUBMIT_RESULT:',
      JSON.stringify(
        {
          hasPayload: Boolean(addRequestPayload),
          payloadSummary: addRequestPayload
            ? {
                titleMatch: addRequestPayload.title === meta.title,
                tid: addRequestPayload.tid,
                human_type2:
                  typeof addRequestPayload.human_type2 === 'object' && addRequestPayload.human_type2 !== null
                    ? addRequestPayload.human_type2.id
                    : addRequestPayload.human_type2,
                dtime: addRequestPayload.dtime,
                topic_id: sanitizeTopicId(addRequestPayload.topic_id),
                topic_name: sanitizeTopicName(addRequestPayload.topic_name),
                hasCreationStatement: Boolean(addRequestPayload.creation_statement),
                no_reprint: addRequestPayload.no_reprint,
                open_elec: addRequestPayload.open_elec ?? null,
                hasCover: Boolean(addRequestPayload.cover),
                hasCover43: Boolean(addRequestPayload.cover43),
              }
            : null,
          http: addResponseResult?.http ?? null,
          code: addResponseResult?.json?.code ?? null,
          hasBvid: Boolean(addResponseResult?.json?.data?.bvid),
        },
        null,
        2
      )
    );

    if (!addResponseResult || addResponseResult.http !== 200 || addResponseResult.json?.code !== 0) {
      await abortIfSecurityGate(page, browser, opts.artifactsDir, 'captcha_on_reject.png');
      console.error('SUBMIT_FAILED_OR_REJECTED');
      await browser.close().catch(() => {});
      process.exit(EXIT_CODES.SUBMIT_REJECTED);
    }

    const receipt = buildSanitizedReceipt(meta, addRequestPayload, addResponseResult, topicSelection);
    const receiptPath = path.join(meta.project, 'output', 'creator-reconciliation', 'official-form.json');
    writeReceiptAtomic(receiptPath, receipt);
    console.log('OFFICIAL_FORM_SAVED:', receiptPath, 'bvid=' + receipt.bvid, 'aid=' + receipt.aid);
  } catch (err) {
    if (page) await maybeScreenshot(page, opts.artifactsDir, 'fatal_error.png', { fullPage: true });
    throw err;
  } finally {
    await browser.close().catch(() => {});
  }
}

async function main(argv = process.argv.slice(2)) {
  const opts = parseArgs(argv);
  if (opts.help) {
    process.stdout.write(USAGE_TEXT);
    return;
  }
  const meta = loadMeta(opts);
  await runSubmission(opts, meta);
}

if (require.main === module) {
  main().catch(err => {
    console.error('FATAL:', err && err.message ? err.message : String(err));
    if (err && err.exitCode === EXIT_CODES.USAGE) {
      process.stderr.write('\nRun with --help for usage.\n');
    }
    process.exit(err && Number.isInteger(err.exitCode) ? err.exitCode : EXIT_CODES.FATAL);
  });
} else {
  module.exports = {
    EXIT_CODES,
    DEFAULT_MIN_DESC_LEN,
    DEFAULT_AI_DECLARATION,
    MAX_TOTAL_TAGS,
    MAX_TOPIC_NAME_LEN,
    DEFAULT_PROXY,
    CREATOR_UPLOAD_URL,
    CAPTCHA_SELECTORS,
    BILIBILI_TID_MAP,
    DEFAULT_BILIBILI_TID,
    USAGE_TEXT,
    sanitizeTopicName,
    sanitizeTopicId,
    normalizeTopicChipLabel,
    matchesTopicChipText,
    prepareTagsForTopic,
    resolveTopicConfig,
    parseArgs,
    resolveBilibiliTid,
    inferWebCategory,
    parseBilibiliMarkdown,
    parseScheduleAt,
    parseCalendarHeader,
    computeMonthDelta,
    loadMeta,
    checkProjectQualityGate,
    assertLocalInputs,
    validateFormDump,
    buildSanitizedReceipt,
    selectActivityTopic,
    detectLoginRedirect,
    classifySecurityGate,
    writeReceiptAtomic,
  };
}
