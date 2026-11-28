import { getRequestConfig } from "next-intl/server";
import { defaultLocale, isLocale } from "@/lib/workspace-locale";

export { defaultLocale, locales, type Locale } from "@/lib/workspace-locale";

export default getRequestConfig(async ({ requestLocale }) => {
  const requested = await requestLocale;
  const locale = isLocale(requested) ? requested : defaultLocale;
  return { locale, messages: (await import(`../messages/${locale}.json`)).default };
});
