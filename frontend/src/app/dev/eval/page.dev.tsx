import type { Metadata } from "next";
import { notFound } from "next/navigation";
import { EvalConsole } from "@/components/eval-console/eval-console";

export const metadata: Metadata = {
  title: "평가 콘솔",
  robots: { index: false, follow: false },
};

export default function EvalConsolePage() {
  if (process.env.NODE_ENV !== "development") notFound();
  return <EvalConsole />;
}
