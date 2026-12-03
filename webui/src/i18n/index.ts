import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import {
  applyDocumentLocale,
  defaultLocale,
  fallbackLocale,
  LOCALE_STORAGE_KEY,
  normalizeLocale,
  persistLocale,
  resolveInitialLocale,
  type SupportedLocale,
} from "./config";

import enCommon from "./locales/en/common.json";
import zhCNCommon from "./locales/zh-CN/common.json";
import zhTWCommon from "./locales/zh-TW/common.json";
import frCommon from "./locales/fr/common.json";
import jaCommon from "./locales/ja/common.json";
import koCommon from "./locales/ko/common.json";
import esCommon from "./locales/es/common.json";
import viCommon from "./locales/vi/common.json";
import idCommon from "./locales/id/common.json";
import { settingsSupplement } from "./settings-supplements";

function withSettingsSupplement<
  T extends { settings: Record<string, unknown> & { apps: Record<string, unknown> } },
>(common: T, locale: string) {
  const supplement = settingsSupplement(locale);
  return {
    ...common,
    settings: {
      ...common.settings,
      apps: { ...common.settings.apps, ...supplement.apps },
      integrations: supplement.integrations,
      pair: supplement.pair,
    },
  };
}

export const resources = {
  en: { common: withSettingsSupplement(enCommon, "en") },
  "zh-CN": { common: withSettingsSupplement(zhCNCommon, "zh-CN") },
  "zh-TW": { common: withSettingsSupplement(zhTWCommon, "zh-TW") },
  fr: { common: withSettingsSupplement(frCommon, "fr") },
  ja: { common: withSettingsSupplement(jaCommon, "ja") },
  ko: { common: withSettingsSupplement(koCommon, "ko") },
  es: { common: withSettingsSupplement(esCommon, "es") },
  vi: { common: withSettingsSupplement(viCommon, "vi") },
  id: { common: withSettingsSupplement(idCommon, "id") },
} as const;

export function currentLocale(): SupportedLocale {
  return normalizeLocale(i18n.resolvedLanguage ?? i18n.language ?? defaultLocale);
}

export async function setAppLanguage(locale: SupportedLocale): Promise<void> {
  await i18n.changeLanguage(locale);
}

if (!i18n.isInitialized) {
  void i18n
    .use(initReactI18next)
    .init({
      resources,
      lng: resolveInitialLocale(),
      fallbackLng: fallbackLocale,
      defaultNS: "common",
      ns: ["common"],
      interpolation: {
        escapeValue: false,
      },
      returnNull: false,
      supportedLngs: Object.keys(resources),
    });
}

const syncLocaleSideEffects = (language: string) => {
  const locale = normalizeLocale(language);
  applyDocumentLocale(locale);
  persistLocale(locale);
};

syncLocaleSideEffects(currentLocale());
i18n.on("languageChanged", syncLocaleSideEffects);

export { LOCALE_STORAGE_KEY };
export default i18n;
