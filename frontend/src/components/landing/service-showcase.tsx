"use client";

import { ArrowRight, ChevronRight } from "lucide-react";

import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";
import { serviceExamples, serviceHeading } from "./service-content";
import styles from "./service-showcase.module.css";

export function ServiceShowcase({ locale }: { locale: string }) {
  const lang = locale === "ko" ? "ko" : "en";
  const first = serviceExamples[0];
  if (!first) return null;

  return (
    <section id="services" className={styles.section} aria-labelledby="service-heading">
      <div className={styles.container}>
        <h2 id="service-heading" className={styles.heading}>
          {serviceHeading[lang]}
        </h2>
        <Tabs className={styles.layout} defaultValue={first.id} orientation="vertical">
          <TabsList className={styles.list} aria-labelledby="service-heading">
            {serviceExamples.map(({ id, icon: Icon, name }) => (
              <TabsTrigger key={id} value={id} className={styles.trigger}>
                <Icon size={21} strokeWidth={1.6} aria-hidden="true" />
                <span>{name[lang]}</span>
                <ChevronRight className={styles.chevron} size={17} aria-hidden="true" />
              </TabsTrigger>
            ))}
          </TabsList>
          {serviceExamples.map((example) => (
            <TabsContent key={example.id} value={example.id} className={styles.panel}>
              <p className={styles.description}>{example.description[lang]}</p>
              <figure className={styles.sample}>
                <figcaption className={styles.fileHeader}>
                  <example.icon size={18} strokeWidth={1.6} aria-hidden="true" />
                  <span>{example.document[lang]}</span>
                </figcaption>
                <dl className={styles.rows}>
                  {example.rows.map((row) => (
                    <div key={row.label.en} className={styles.row}>
                      <dt>{row.label[lang]}</dt>
                      <dd>
                        {row.previous && (
                          <>
                            <del>{row.previous[lang]}</del>
                            <ArrowRight className={styles.arrow} size={15} aria-hidden="true" />
                          </>
                        )}
                        <strong>{row.value[lang]}</strong>
                      </dd>
                    </div>
                  ))}
                </dl>
                <p className={styles.status}>{example.status[lang]}</p>
              </figure>
            </TabsContent>
          ))}
        </Tabs>
      </div>
    </section>
  );
}
