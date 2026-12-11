import { apiClient } from "@/lib/api-client";

export interface SkillItem {
  id: string;
  name: string;
  description: string;
  source: string;
  source_path?: string | null;
  enabled: boolean;
  status: "available" | "disabled" | "missing";
  toggle_readonly: boolean;
  requires_tool?: string | null;
}

export interface SkillList {
  items: SkillItem[];
  enabled_count: number;
}

export function fetchSkills(signal?: AbortSignal) {
  return apiClient.get<SkillList>("/workbench/runtime/skills", { signal });
}
