const schema = require("./workspace-view-options.json");
const darkThemes = require("./workspace-dark-themes.json");
const fields = Object.keys(schema.defaults);
const fontPattern = /^[\p{L}\p{M}\p{N}][\p{L}\p{M}\p{N} _.-]{0,79}$/u;

function isValue(key, value) {
  if (key === "locale") return value === "en" || value === "ko";
  if (key === "theme") return ["light", "dark", "system"].includes(value);
  if (key === "darkTheme")
    return typeof value === "string" && (value === "default" || Object.hasOwn(darkThemes, value));
  if (key === "accent") return value === "default" || (typeof value === "string" && /^#[0-9a-f]{6}$/i.test(value));
  if (key === "readingFullWidth" || key === "sidebarCollapsed") return typeof value === "boolean";
  if (key === "uiFont")
    return typeof value === "string" && value === value.trim() && fontPattern.test(value);
  const range = schema.ranges[key];
  return !!range && Number.isInteger(value) && value >= range.min &&
    value <= range.max && (value - range.min) % range.step === 0;
}

function parseFiniteNumber(value) {
  if (typeof value === "string" && value.trim() === "") return undefined;
  const num = typeof value === "string" ? Number(value) : value;
  return typeof num === "number" && Number.isFinite(num) ? num : undefined;
}

function clampRange(key, value) {
  const num = parseFiniteNumber(value);
  if (num === undefined) return undefined;
  const { min, max } = schema.ranges[key];
  return Math.min(max, Math.max(min, Math.round(num)));
}

/**
 * Existing profiles saved with per-area font sizes or separate chat/composer fonts
 * migrate once onto the single app font and base text size. A profile saved before
 * any text size setting keeps the 13px chat it showed; a legacy chatSize above the
 * 20px baseSize cap raises uiScale proportionally so effective text size is preserved.
 */
function readValues(stored, existing = stored !== null && typeof stored === "object") {
  const storedBase = clampRange("baseSize", stored?.baseSize);
  const rawLegacyChat = storedBase === undefined ? parseFiniteNumber(stored?.chatSize) : undefined;
  const values = Object.fromEntries(fields.map((key) => {
    let value = stored?.[key];
    if (key === "readingFullWidth" && (value === null || value === undefined) && stored?.readingWidth === "full")
      value = true;
    if (typeof value === "string" && schema.ranges[key]) {
      const preset = schema.legacy[key];
      value = preset && Object.hasOwn(preset, value) ? preset[value] : value.trim() === "" ? undefined : Number(value);
    }
    if (key === "baseSize") {
      value = storedBase ?? clampRange("baseSize", rawLegacyChat) ?? (existing ? schema.previousDefaults.baseSize : undefined);
    }
    if (key === "uiFont" && (!isValue("uiFont", value) || value === "app")) {
      for (const fallback of [stored?.chatFont, stored?.composerFont]) {
        if (isValue("uiFont", fallback) && fallback !== "app") {
          value = fallback;
          break;
        }
      }
    }
    if (isValue(key, value)) return [key, value];
    return [key, schema.defaults[key]];
  }));
  if (rawLegacyChat !== undefined && rawLegacyChat > schema.ranges.baseSize.max) {
    values.uiScale = clampRange("uiScale", values.uiScale * (rawLegacyChat / schema.ranges.baseSize.max)) ?? values.uiScale;
  }
  return values;
}

module.exports = { fields, isValue, readValues };
