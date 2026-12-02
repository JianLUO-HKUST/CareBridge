/** 节奏手愈 Web — 常量（自小程序逻辑迁移，不改原工程） */
export const Gesture = {
  NONE: 'none',
  PALM: 'palm',
  FIST: 'fist',
}

export const GAME_CONFIG = {
  phase1: {
    bpm: 125,
    introBeats: 4,
    beatsPerRound: 4,
    rounds: 8,
    toleranceBeats: 1,
  },
  phase2: {
    bpm: 125,
    introBeats: 4,
    beatsPerRound: 4,
    toleranceBeats: 2,
    rounds: 8,
  },
  phase3: {
    bpm: 125,
    introBeats: 4,
    beatsPerRound: 4,
    toleranceBeats: 2,
    rounds: 10,
  },
}

export const GESTURE_LABELS = {
  palm: { both: '双手张开', left: '左手张开', right: '右手张开' },
  fist: { both: '双手握拳', left: '左手握拳', right: '右手握拳' },
}

export const IMAGE_PATHS = {
  palmLeft: '../static/images/clap1.png',
  fistLeft: '../static/images/fist1.png',
  palmRight: '../static/images/clap2.png',
  fistRight: '../static/images/fist2.png',
  kid: '../static/images/kid.jpg',
  kidPalmFist: '../static/images/kid1.png',
  kidFistFist: '../static/images/kid2.jpg',
  kidPalmPalm: '../static/images/kid3.jpg',
  kidFistPalm: '../static/images/kid4.jpg',
}

export const MEDIA_PATHS = {
  kidVideo: '../static/images/kid.mp4',
}

export const AUDIO_PATHS = {
  bgmPhase1: '../static/audio/bgm/kid.m4a',
  bgmDefault: '../static/audio/bgm/music.m4a',
  ding: '../static/audio/sfx/ding.mp3',
  dingHigh: '../static/audio/sfx/ding_high.mp3',
  dingLow: '../static/audio/sfx/ding_low.mp3',
}

export const SPEED_MARKS = [0.8, 0.9, 1.0, 1.1, 1.2]
export const SPEED_STORAGE_KEY = 'carebridgeV0_trainSpeedRate'
export const DEFAULT_SPEED_RATE = 1.0
export const BASE_RIPPLE_DURATION = 0.4

export const SETTINGS_STORAGE_KEY = 'carebridgeV0_handHealUserSettings'

export const COGNITIVE_LEVEL_OPTIONS = [
  { value: 'mild', label: '轻度' },
  { value: 'moderate', label: '中度' },
  { value: 'severe', label: '重度' },
]

export const MOTOR_ABILITY_OPTIONS = [
  { value: 'normal', label: '正常' },
  { value: 'weak', label: '较弱' },
  { value: 'impaired', label: '受损' },
]

export const DIFFICULTY_LEVEL_OPTIONS = [
  { value: 'slow', label: '慢速', rate: 0.8 },
  { value: 'slower', label: '偏慢', rate: 0.9 },
  { value: 'standard', label: '标准', rate: 1.0 },
  { value: 'faster', label: '偏快', rate: 1.1 },
  { value: 'fast', label: '快速', rate: 1.2 },
  { value: 'auto', label: '自动', rate: null },
]

/** 认知分级 → 基础节拍速度 */
const COGNITIVE_BASE_RATE = {
  severe: 0.8,
  moderate: 0.9,
  mild: 1.0,
}

/** 上肢能力 → 速度偏移（再降档） */
const MOTOR_RATE_OFFSET = {
  impaired: -0.2,
  weak: -0.1,
  normal: 0,
}

export const DEFAULT_USER_SETTINGS = {
  cognitive_level: 'mild',
  motor_ability: 'normal',
  difficulty_level: 'auto',
  target_duration: 5,
}

/**
 * 基于认知障碍分级 + 上肢运动能力 → 自动节拍速度
 * 重度 0.8 / 中度 0.9 / 轻度 1.0；受损 -0.2 / 较弱 -0.1 / 正常 0；钳位 [0.8, 1.2]
 */
export function resolveAutoBeatRate(cognitiveLevel, motorAbility) {
  const base = COGNITIVE_BASE_RATE[cognitiveLevel] ?? COGNITIVE_BASE_RATE.mild
  const offset = MOTOR_RATE_OFFSET[motorAbility] ?? 0
  return clampSpeedRate(base + offset)
}

/** 按设置中的训练难度解析本次固定节拍倍速 */
export function resolveDifficultyBeatRate(settings) {
  const s = normalizeUserSettings(settings || getStoredUserSettings())
  if (s.difficulty_level === 'auto') {
    return resolveAutoBeatRate(s.cognitive_level, s.motor_ability)
  }
  const opt = DIFFICULTY_LEVEL_OPTIONS.find((o) => o.value === s.difficulty_level)
  return clampSpeedRate(opt && opt.rate != null ? opt.rate : DEFAULT_SPEED_RATE)
}

export function getStoredUserSettings() {
  try {
    const raw = localStorage.getItem(SETTINGS_STORAGE_KEY)
    if (!raw) return { ...DEFAULT_USER_SETTINGS }
    const parsed = JSON.parse(raw)
    return normalizeUserSettings(parsed)
  } catch (e) {
    return { ...DEFAULT_USER_SETTINGS }
  }
}

export function setStoredUserSettings(settings) {
  const value = normalizeUserSettings(settings)
  try {
    localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(value))
  } catch (e) {
    // ignore
  }
  // 保存设置时同步写入本次训练节拍倍速（单次训练固定）
  setStoredSpeedRate(resolveDifficultyBeatRate(value))
  return value
}

export function normalizeUserSettings(input) {
  const src = input && typeof input === 'object' ? input : {}
  const cognitive = COGNITIVE_LEVEL_OPTIONS.some((o) => o.value === src.cognitive_level)
    ? src.cognitive_level
    : DEFAULT_USER_SETTINGS.cognitive_level
  const motor = MOTOR_ABILITY_OPTIONS.some((o) => o.value === src.motor_ability)
    ? src.motor_ability
    : DEFAULT_USER_SETTINGS.motor_ability
  const difficulty = DIFFICULTY_LEVEL_OPTIONS.some((o) => o.value === src.difficulty_level)
    ? src.difficulty_level
    : DEFAULT_USER_SETTINGS.difficulty_level
  let duration = Number(src.target_duration)
  if (!Number.isFinite(duration) || duration <= 0) {
    duration = DEFAULT_USER_SETTINGS.target_duration
  }
  duration = Math.min(60, Math.max(1, Math.round(duration * 10) / 10))
  return {
    cognitive_level: cognitive,
    motor_ability: motor,
    difficulty_level: difficulty,
    target_duration: duration,
  }
}

export function clampSpeedRate(rate) {
  const n = Number(rate)
  if (!n || Number.isNaN(n)) return DEFAULT_SPEED_RATE
  if (n < 0.8) return 0.8
  if (n > 1.2) return 1.2
  return Math.round(n * 10) / 10
}

export function getStoredSpeedRate() {
  try {
    const stored = localStorage.getItem(SPEED_STORAGE_KEY)
    return clampSpeedRate(stored != null && stored !== '' ? stored : DEFAULT_SPEED_RATE)
  } catch (e) {
    return DEFAULT_SPEED_RATE
  }
}

export function setStoredSpeedRate(rate) {
  const value = clampSpeedRate(rate)
  try {
    localStorage.setItem(SPEED_STORAGE_KEY, String(value))
  } catch (e) {
    // ignore
  }
  return value
}

export function getRippleDuration(rate) {
  return BASE_RIPPLE_DURATION / clampSpeedRate(rate)
}
