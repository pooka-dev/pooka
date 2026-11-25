import { createTranslator } from "next-intl";
import { headers } from "next/headers";

import en from "../../../messages/product-landing/en.json";
import ko from "../../../messages/product-landing/ko.json";

const messages = { en, ko };
export type LandingLanguage = keyof typeof messages;
export type LandingParams = Promise<{ lang?: string | string[] }>;

// Language is scoped to the public home. Desktop routes keep their configured locale.
export async function landingLanguage(params: LandingParams): Promise<LandingLanguage> {
  const { lang } = await params;
  if (lang === "en" || lang === "ko") return lang;
  const accepted = (await headers()).get("accept-language") ?? "";
  const supported = accepted
    .split(",")
    .map((range) => {
      const [tag = "", weight] = range.trim().toLowerCase().split(";");
      const quality = weight ? Number(weight.trim().replace(/^q=/, "")) : 1;
      return { base: tag.split("-")[0], quality };
    })
    .filter(({ base, quality }) => (base === "en" || base === "ko") && quality > 0);
  return supported.sort((a, b) => b.quality - a.quality)[0]?.base === "ko" ? "ko" : "en";
}

export const landingTranslations = (locale: LandingLanguage) =>
  createTranslator({ locale, messages: messages[locale] });
