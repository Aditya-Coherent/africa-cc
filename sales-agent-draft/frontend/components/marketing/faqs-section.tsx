import {
  Accordion,
  AccordionContent,
  AccordionItem,
  AccordionTrigger,
} from "@/components/ui/accordion";
import { SUPPORT_EMAIL } from "@/lib/config";

export function FaqsSection() {
  return (
    <div className="mx-auto w-full max-w-5xl space-y-6">
      <div className="space-y-1">
        <h2 className="font-semibold text-2xl md:text-3xl" style={{ color: "var(--text)", letterSpacing: "-0.02em" }}>
          Frequently asked
        </h2>
        <p style={{ fontSize: 13, color: "var(--text-muted)" }}>
          Still have questions?{" "}
          <a href={`mailto:${SUPPORT_EMAIL}`} style={{ color: "var(--accent)", textDecoration: "none" }}>
            Email us →
          </a>
        </p>
      </div>
      <Accordion className="rounded-lg border" collapsible type="single" style={{ borderColor: "var(--border)", background: "var(--surface)" }}>
        {questions.map((item) => (
          <AccordionItem className="px-4" key={item.id} value={item.id} style={{ borderColor: "var(--border)" }}>
            <AccordionTrigger className="py-4 hover:no-underline focus-visible:underline focus-visible:ring-0" style={{ fontSize: 13, fontWeight: 600, color: "var(--text)" }}>
              {item.title}
            </AccordionTrigger>
            <AccordionContent className="pb-4" style={{ fontSize: 13, lineHeight: 1.7, color: "var(--text-secondary)" }}>
              {item.content}
            </AccordionContent>
          </AccordionItem>
        ))}
      </Accordion>
    </div>
  );
}

const questions = [
  {
    id: "agent-what",
    title: "What is CoherentConnect?",
    content: "CoherentConnect is an always-on B2B sales agent. It works 24×7 in the background — finding the right companies, identifying decision-makers, writing personalised emails, and sending them at the right time with automatic follow-up. You set it up once; it keeps working while you focus on calls.",
  },
  {
    id: "agent-how",
    title: "How does the agent work?",
    content: (
      <ol style={{ margin: "4px 0 0", paddingLeft: 18, display: "flex", flexDirection: "column", gap: 4 }}>
        <li><strong>Watches</strong> — scans news, market movements, and industry signals every day.</li>
        <li><strong>Finds</strong> — picks companies where a trigger event creates a genuine buying moment for what you sell.</li>
        <li><strong>Matches</strong> — identifies the right decision-makers and drafts one tailored email per stakeholder.</li>
        <li><strong>Sends</strong> — dispatches at the best local time for each recipient and follows up if there&apos;s no reply.</li>
        <li><strong>Learns</strong> — drops companies that don&apos;t engage and doubles down on patterns that do.</li>
      </ol>
    ),
  },
  {
    id: "co-focus",
    title: "Can I tell it which industries or accounts to focus on?",
    content: "Yes. In your profile you list the industries, company sizes (startup, MSME, mid, large), and named accounts you care about. The agent stays within those boundaries — no random fan-out.",
  },
  {
    id: "outreach-from",
    title: "Who does the email come from?",
    content: "Your own Microsoft Outlook account. The desktop companion places drafts into Outlook and sends them as you — replies land in your Outlook inbox like any other email, and the agent never intercepts your conversations.",
  },
  {
    id: "outreach-edit",
    title: "Can I review or edit emails before they go out?",
    content: "Yes. Every draft sits in a review queue before sending. You can edit, approve, or skip any email. You can also stay in full manual mode — the agent drafts, you send — with no automatic delivery until you're ready.",
  },
  {
    id: "desktop-data",
    title: "Does the desktop client read my files or mailbox?",
    content: "Only what's needed to do its job, and nothing else. It places approved drafts into your Outlook Drafts/Sent folders, and it watches your Outlook inbox only for replies, read receipts, and bounces matching outreach the agent has sent — matched by Outlook's ConversationID. It does not read other emails, does not scan files, folders, contacts (unless you press Import), browsing history, calendar, microphone, camera, or any other application on your machine.",
  },
  {
    id: "setup-start",
    title: "How do I get started?",
    content: (
      <ol style={{ margin: "4px 0 0", paddingLeft: 18, display: "flex", flexDirection: "column", gap: 4 }}>
        <li>Sign up and complete the short onboarding — company, products, target industries, and ideal customer profile.</li>
        <li>Install the desktop companion and link it to your Microsoft Outlook so the agent can send from your address.</li>
        <li>Turn the agent on. First results usually appear within an hour.</li>
      </ol>
    ),
  },
  {
    id: "setup-pause",
    title: "Can I pause the agent at any time?",
    content: "Yes. One toggle in Settings pauses all outreach instantly — nothing queued is sent, nothing new is drafted. Turning it back on picks up where it left off.",
  },
  {
    id: "billing-change",
    title: "Can I change or cancel my plan at any time?",
    content: "Yes — upgrade or downgrade from billing settings at any time. Upgrades take effect immediately; downgrades apply at the next billing date. No lock-in, and we offer a 7-day refund window on first purchases.",
  },
  {
    id: "billing-currency",
    title: "Which currency will I be billed in?",
    content: "Pricing is shown in your local currency — INR for India (with 18% GST), USD for the US, EUR/GBP for other supported regions. You can override the display currency with the selector on the pricing page.",
  },
];
