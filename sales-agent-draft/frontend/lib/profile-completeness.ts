import type { UserProfile } from "./types";

export type MissingField = "own_company" | "own_products" | "icp_personas";

export interface CompletenessResult {
  ok: boolean;
  missing: MissingField[];
}

const FIELD_LABELS: Record<MissingField, string> = {
  own_company: "your company name",
  own_products: "at least one product or service",
  icp_personas: "at least one ICP persona with a title",
};

export function profileCompleteness(p: UserProfile | null | undefined): CompletenessResult {
  const missing: MissingField[] = [];
  if (!p) {
    return { ok: false, missing: ["own_company", "own_products", "icp_personas"] };
  }
  if (!p.own_company || !p.own_company.trim()) missing.push("own_company");
  if (!p.own_products || p.own_products.length === 0) missing.push("own_products");
  const hasPersonaWithTitle = (p.icp_personas ?? []).some(
    (persona) =>
      (!!persona.title && !!persona.title.trim()) ||
      (!!persona.alt_title && !!persona.alt_title.trim()),
  );
  if (!hasPersonaWithTitle) missing.push("icp_personas");
  return { ok: missing.length === 0, missing };
}

export function describeMissing(missing: MissingField[]): string {
  return missing.map((m) => FIELD_LABELS[m]).join(", ");
}
