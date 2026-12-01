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
  if (key === "uiFont" || key === "chatFont" || key === "composerFont")
    return typeof value === "string" && value === value.trim() && fontPattern.test(value);
  const range = schema.ranges[key];
  return !!range && Number.isInteger(value) && value >= range.min &&
    value <= range.max && (value - range.min) % range.step === 0;
}

function readValues(stored) {
  return Object.fromEntries(fields.map((key) => {
    let value = stored?.[key];
    if (key === "readingFullWidth" && (value === null || value === undefined) && stored?.readingWidth === "full")
      value = true;
    if (typeof value === "string" && schema.ranges[key]) {
      const preset = schema.legacy[key];
      value = preset && Object.hasOwn(preset, value) ? preset[value] : Number(value);
    }
    return [key, isValue(key, value) ? value : schema.defaults[key]];
  }));
}

module.exports = { fields, isValue, readValues };
