"use client";

import { useRouter } from "next/navigation";

import { Button } from "@/components/ui/button";

export function NotFoundBackButton({ label }: { label: string }) {
  const router = useRouter();
  return (
    <Button variant="outline" onClick={() => router.back()}>
      {label}
    </Button>
  );
}
