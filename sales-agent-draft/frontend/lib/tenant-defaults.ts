/**
 * Tenant-specific seed data for onboarding.
 * Separated from the wizard component so it's easy to find and update.
 */
import type { ProductEntry } from "./types"

export const CMI_DEFAULT_PRODUCTS: ProductEntry[] = [
  { name: "Market Intelligence", value_prop: "Turn market uncertainty into strategic advantage — precise insights on competitive dynamics, demand shifts, and emerging risks before they become consensus.", case_studies: [], target_roles: ["CEO", "Strategy", "Business Development"], relevant_event_types: ["market_shift", "disruption", "trade"] },
  { name: "Technology Research", value_prop: "Identify technology opportunities and risks ahead of your competitors — AI/automation landscape, vendor evaluation, patent analysis, and tech adoption benchmarks.", case_studies: [], target_roles: ["CTO", "Technology", "Product", "Engineering"], relevant_event_types: ["technology", "disruption"] },
  { name: "Competitive Intelligence", value_prop: "Know exactly what your competitors are doing — M&A tracking, strategy shifts, product launches, pricing moves, and win/loss analysis.", case_studies: [], target_roles: ["CEO", "CFO", "Strategy", "Sales", "Marketing"], relevant_event_types: ["market_shift", "expansion", "partnership"] },
  { name: "Procurement Intelligence", value_prop: "Reduce sourcing costs and de-risk your supply chain with supplier benchmarking, cost analysis, and contract intelligence tailored to your category.", case_studies: [], target_roles: ["CFO", "Procurement", "COO", "Supply Chain"], relevant_event_types: ["trade", "regulation", "disruption"] },
  { name: "Cross Border Expansion", value_prop: "Enter new markets with confidence — regulatory advisory, local partner identification, market entry strategy, and demand validation for international expansion.", case_studies: [], target_roles: ["CEO", "Business Development", "Strategy"], relevant_event_types: ["trade", "expansion", "regulation"] },
  { name: "Market Monitoring", value_prop: "Stay ahead with real-time tracking of your market — competitor moves, regulatory changes, customer sentiment, and emerging signals delivered as weekly intelligence briefs.", case_studies: [], target_roles: ["CEO", "Strategy", "Marketing", "Sales"], relevant_event_types: ["market_shift", "regulation", "trade"] },
]

export const CMI_DEFAULT_INDUSTRIES = [
  "Fintech & BFSI", "IT & Software", "Manufacturing", "Healthcare & Pharma",
  "Logistics & Supply Chain", "Retail & FMCG",
]
