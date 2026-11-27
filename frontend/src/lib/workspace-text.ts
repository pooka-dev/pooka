import en from "../../messages/workspace/en.json";
import ko from "../../messages/workspace/ko.json";
import type { Locale } from "./workspace-locale";

const messages: Record<Locale, Record<string, string>> = { en, ko };
export type Value = string | number | bigint | boolean | null | undefined;
export type WorkspaceText = ((key: string, values?: readonly Value[]) => string) & { locale: Locale };

export function workspaceText(locale: Locale, key: string, values: readonly Value[] = []) {
  const catalog = messages[locale];
  const text = Object.hasOwn(catalog, key) ? catalog[key]! : key;
  return text.replace(/\{(\d+)\}/g, (token, index: string) => {
    const value = values[Number(index)];
    return value === undefined ? token : String(value);
  });
}
