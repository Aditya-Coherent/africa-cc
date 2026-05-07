import { SUPPORT_EMAIL } from "@/lib/config"

// Re-export so existing importers keep working
export { SUPPORT_EMAIL as CONTACT_EMAIL }
export const LINKEDIN_URL = "https://www.linkedin.com/company/coherent-market-insights"

export interface Office {
  title: string
  address: string
  phone: string
}

export const OFFICES: Office[] = [
  {
    title: "SALES OFFICE (U.S.)",
    address: "533 Airport Boulevard, Suite 400,\nBurlingame, CA 94010,\nUnited States",
    phone: "+1-252-477-1362",
  },
  {
    title: "SALES OFFICE (U.K.)",
    address: "Coherent Market Insights Pvt Ltd, Office 15811,\n182–184 High Street North, East Ham,\nLondon E6 2JA, United Kingdom",
    phone: "+44-203-957-8553 / +44-203-949-5508",
  },
  {
    title: "ASIA PACIFIC INTELLIGENCE CENTER (INDIA)",
    address: "401-402, Bremen Business Center,\nUniversity Road, Aundh,\nPune – 411007, India",
    phone: "8482850837",
  },
]

// Container constants used across all public/marketing pages
export const MAX_W = "min(1800px, 100%)"
export const H_PAD = "clamp(24px, 5vw, 120px)"
