import type { Metadata } from "next";
import Image from "next/image";
import Link from "next/link";
import { ArrowRight, BookOpen, Globe2, HardDrive, Layers2, ScanLine, Sparkles } from "lucide-react";

import {
  landingLanguage,
  landingTranslations,
  type LandingParams,
} from "@/components/landing/landing-language";
import { ServiceShowcase } from "@/components/landing/service-showcase";
import { serviceExamples } from "@/components/landing/service-content";
import { JsonLd } from "@/components/seo/json-ld";
import { SITE } from "@/lib/seo";
import styles from "./landing.module.css";

const artwork = "/landing/workspace-still-life.webp";
const brandLine = "Bring your agent. Own your workflow.";

type Props = { searchParams: LandingParams };

export async function generateMetadata({ searchParams }: Props): Promise<Metadata> {
  const lang = await landingLanguage(searchParams);
  const description = landingTranslations(lang)("meta");
  const title = `pooka — ${brandLine}`;
  return {
    title: { absolute: "pooka" },
    description,
    keywords: ["pooka", "local-first", "AI workspace", "open source"],
    alternates: {
      canonical: "/",
      languages: { ko: "/?lang=ko", en: "/?lang=en", "x-default": "/" },
    },
    openGraph: {
      type: "website",
      siteName: "pooka",
      title,
      description,
      url: "/",
      locale: lang === "ko" ? "ko_KR" : "en_US",
      images: [artwork],
    },
    twitter: { card: "summary_large_image", title, description, images: [artwork] },
  };
}

function Wordmark({ label }: { label: string }) {
  return (
    <a className={styles.wordmark} aria-label={label} href="#top">
      <span aria-hidden="true" className={styles.mark}>
        <Sparkles />
      </span>
      <span>pooka</span>
    </a>
  );
}

export default async function LandingPage({ searchParams }: Props) {
  const lang = await landingLanguage(searchParams);
  const t = landingTranslations(lang);
  const principles = [
    { icon: HardDrive, title: t("deviceTitle"), body: t("deviceBody") },
    { icon: Layers2, title: t("agentTitle"), body: t("agentBody") },
    { icon: ScanLine, title: t("privacyTitle"), body: t("privacyBody") },
  ];

  return (
    <div className={styles.page} lang={lang} id="top">
      <JsonLd
        data={{
          "@context": "https://schema.org",
          "@type": "WebPage",
          name: "pooka",
          url: SITE.url,
          description: t("meta"),
        }}
      />
      <header className={styles.header}>
        <div className={styles.bar}>
          <Wordmark label={t("home")} />
          <nav aria-label={t("nav")} className={styles.nav}>
            {serviceExamples.length > 0 && <a href="#services">{t("services")}</a>}
            <a href="#how">{t("start")}</a>
            <a
              href={lang === "ko" ? "/?lang=en" : "/?lang=ko"}
              className={styles.language}
              aria-label={t("language") + " · " + (lang === "ko" ? "English" : "한국어")}
              hrefLang={lang === "ko" ? "en" : "ko"}
              lang={lang === "ko" ? "en" : "ko"}
            >
              <Globe2 size={16} aria-hidden="true" />
              {lang === "ko" ? "English" : "한국어"}
            </a>
          </nav>
        </div>
      </header>

      <main id="main" tabIndex={-1}>
        <section className={styles.hero} aria-labelledby="landing-title">
          <div className={styles.heroCopy}>
            <p className={styles.category}>
              <span aria-hidden="true" />
              {t("category")}
            </p>
            <h1 id="landing-title" lang="en">
              Bring your agent.
              <br />
              <em>
                Own your
                <br className={styles.artBreak} /> workflow.
              </em>
            </h1>
            <p className={styles.intro}>{t("description")}</p>
            <div className={styles.actions}>
              <Link href="/prototype" className={styles.primary}>
                {t("preview")} <ArrowRight size={18} aria-hidden="true" />
              </Link>
              <a href="#how" className={styles.textLink}>
                <BookOpen size={17} aria-hidden="true" />
                {t("install")}
              </a>
            </div>
          </div>
          <div className={styles.art}>
            <Image src={artwork} alt="" fill sizes="(max-width: 760px) 100vw, 52vw" priority />
          </div>
        </section>

        <section className={styles.principles} aria-label={t("principles")}>
          <div className={styles.principleGrid}>
            {principles.map(({ icon: Icon, title, body }) => (
              <div className={styles.principle} key={title}>
                <Icon
                  className={styles.principleIcon}
                  size={21}
                  strokeWidth={1.6}
                  aria-hidden="true"
                />
                <div>
                  <h2>{title}</h2>
                  <p>{body}</p>
                </div>
              </div>
            ))}
          </div>
        </section>
        <div id="features">
          <ServiceShowcase locale={lang} />
        </div>

        <section className={styles.start} id="how" aria-labelledby="start-title">
          <div className={styles.startInner}>
            <div>
              <h2 id="start-title">{t("startTitle")}</h2>
              <p>{t("startBody")}</p>
            </div>
            <div className={styles.commands}>
              <pre>
                <code>{"make install officecli archify kordoc\nmake desktop"}</code>
              </pre>
              <details id="faq">
                <summary>{t("package")}</summary>
                <p>
                  <code>make desktop-package</code>
                </p>
                <p>{t("packageOutput")}</p>
              </details>
            </div>
          </div>
        </section>
      </main>
      <footer className={styles.footer}>
        <Wordmark label={t("home")} />
        <div className={styles.footerLinks}>
          <a href="#how">{t("install")}</a>
          <Link href="/login">{t("signIn")}</Link>
        </div>
      </footer>
    </div>
  );
}
