import type { Metadata } from "next"
import { LegalDocPage, type TocItem } from "@/components/legal/LegalDocPage"
import { Section, P, Ul, Ol, Strong, LegalContactCard } from "@/components/legal/prose"

export const metadata: Metadata = {
  title: "Disclaimer — CoherentConnect",
  description: "Disclaimers regarding the use of CoherentConnect's services, the signals it surfaces, and what the desktop client does and does not access on your machine.",
}

const TOC: TocItem[] = [
  { id: "general",         num: "1", title: "General Disclaimer" },
  { id: "no-advice",       num: "2", title: "No Professional Advice" },
  { id: "signal-accuracy", num: "3", title: "Accuracy of Signals and Contacts" },
  { id: "desktop-no-store",num: "4", title: "Desktop Client — What It Does NOT Access or Store" },
  { id: "outreach",        num: "5", title: "You Are the Sender of Record" },
  { id: "third-party",     num: "6", title: "Third-Party Links and Sources" },
  { id: "no-results",      num: "7", title: "No Guarantee of Results" },
  { id: "availability",    num: "8", title: "Service Availability" },
  { id: "liability",       num: "9", title: "Limitation of Liability" },
  { id: "contact",         num: "10",title: "Contact" },
]

export default function DisclaimerPage() {
  return (
    <LegalDocPage
      title="Disclaimer"
      toc={TOC}
      sidebarNote={
        <>
          <p style={{ margin: "0 0 4px", fontSize: 11, fontWeight: 600, color: "var(--text)" }}>Read also</p>
          <p style={{ margin: 0, fontSize: 11.5, color: "var(--text-secondary)" }}>
            <a href="/terms-and-conditions" style={{ color: "var(--accent)" }}>Terms</a>
            {" · "}
            <a href="/privacy-policy" style={{ color: "var(--accent)" }}>Privacy</a>
          </p>
        </>
      }
      intro={
        <>
          <strong style={{ color: "var(--text)" }}>CoherentConnect</strong>, operated by{" "}
          <strong style={{ color: "var(--text)" }}>Coherent Market Insights Pvt Ltd</strong> (Pune, India),
          provides information and tools for B2B sales intelligence{" "}
          <strong style={{ color: "var(--text)" }}>&ldquo;AS IS&rdquo;</strong> and{" "}
          <strong style={{ color: "var(--text)" }}>&ldquo;AS AVAILABLE&rdquo;</strong> without
          warranties of any kind, express or implied, including warranties of accuracy,
          completeness, merchantability, or fitness for a particular purpose. This page sets
          out what our autonomous agent can and cannot reliably do, what the desktop companion
          client does and does not touch on your machine, and the limits of what you should
          rely on when acting on the information we surface. Please read it alongside our{" "}
          <a href="/terms-and-conditions" style={{ color: "var(--accent)" }}>Terms and Conditions</a>{" "}and{" "}
          <a href="/privacy-policy" style={{ color: "var(--accent)" }}>Privacy Policy</a>.
        </>
      }
    >
      <Section id="general" num="1" title="General Disclaimer">
        <P>
          The CoherentConnect web application, desktop client, APIs, and any related
          materials (together, the &ldquo;Service&rdquo;) are provided{" "}
          <Strong>&ldquo;as is&rdquo; and &ldquo;as available&rdquo;</Strong>. To the
          maximum extent permitted by law, we make no warranties, express or implied,
          regarding the Service, including warranties of merchantability, fitness for a
          particular purpose, accuracy, or non-infringement.
        </P>
        <P>
          Your use of the Service is at your own risk. You are solely responsible for
          the decisions you make based on what the Service shows you.
        </P>
      </Section>

      <Section id="no-advice" num="2" title="No Professional Advice">
        <P>
          CoherentConnect is a sales-intelligence and outreach tool. Nothing the Service
          surfaces — including market signals, company summaries, contact suggestions,
          or generated emails — constitutes legal, financial, investment, tax,
          accounting, regulatory, or other professional advice.
        </P>
        <P>
          If a decision has legal, financial, or compliance consequences, consult a
          qualified professional. Do not treat agent output as a substitute for your
          own judgement or expert review.
        </P>
      </Section>

      <Section id="signal-accuracy" num="3" title="Accuracy of Signals and Contacts">
        <P>
          The agent ingests publicly available news, filings, research feeds, and other
          third-party sources to surface market signals, company information, and
          decision-maker contacts. While we apply reasonable care to deduplicate, score,
          and filter this content, we do not guarantee that any individual signal,
          summary, contact record, or affiliation is accurate, current, or complete.
        </P>
        <P>You acknowledge that:</P>
        <Ul items={[
          "Public sources can be wrong, outdated, or contradictory.",
          "People change roles and organisations frequently.",
          "Automated extraction can misattribute facts to companies or individuals.",
          "Translations, name variants, and entity disambiguation are best-effort.",
        ]} />
        <P>
          <Strong>Verify any fact that matters to a business decision before acting on
          it.</Strong> Treat the agent&apos;s output as a starting point for research,
          not a finished citation.
        </P>
      </Section>

      <Section id="desktop-no-store" num="4" title="Desktop Client — What It Touches and What It Does Not">
        <P>
          The CoherentConnect desktop client is a thin, scoped companion to the web
          app. It is not a general-purpose agent or file scanner on your machine. This
          section explains, in plain English, exactly what it touches.
        </P>
        <P><Strong>What the desktop client uses on your machine:</Strong></P>
        <Ul items={[
          <>It writes the emails you approved into your Outlook so they go out from your address, and checks that they were sent.</>,
          <>From your Outlook inbox it only pulls in the replies, read receipts, and bounce notices for messages the agent sent for you — so you can see them inside the app and the agent can suggest a follow-up. Anything else in your inbox is left alone.</>,
          <>It pulls your Outlook contacts into the app so you can browse and reach them from one place. This happens on a regular sync (about every five minutes while the app is open) and when you press <Strong>Sync</Strong> yourself. You can stop it any time by closing the app.</>,
          <>It remembers your settings, the contacts it imported, and the current outreach queue locally on your machine, so you can review them offline.</>,
        ]} />
        <P><Strong>What the desktop client does NOT access:</Strong></P>
        <Ol items={[
          <><Strong>It does not scan files, documents, photos, source code, downloads, or any other folder on your disk</Strong> outside its own application data.</>,
          <><Strong>It does not read messages in your Inbox unrelated to outreach the agent has sent.</Strong> The reply scan is strictly scoped to agent-originated conversations.</>,
          <><Strong>It does not access your calendar, browsing history, or clipboard.</Strong></>,
          <><Strong>It does not access your microphone, camera, keystrokes, or screen contents.</Strong></>,
          <><Strong>It does not scan or interact with other applications</Strong> running on your machine.</>,
          <><Strong>It does not run a background data-collection process.</Strong> When the client is closed, no telemetry is silently transmitted.</>,
        ]} />
        <P>
          The only data that flows between the desktop client and our servers is
          (a) the outreach drafts, recipient list, and schedule generated for your
          account inside CoherentConnect; (b) reply, read-receipt, and bounce status
          for those specific outreaches; and (c) the Personal Access Token used to
          authenticate the connection. You can revoke that token at any time from
          the web app, and you can clear the local cache from{" "}
          <Strong>Settings &rarr; Web Sync</Strong> in the desktop client.
        </P>
        <P>
          We do not and will not use the desktop client as a channel to exfiltrate,
          analyse, or monetise content on your computer. If a future version ever
          needs an additional permission, we will ask you in plain language,
          document the exact scope, and let you decline.
        </P>
      </Section>

      <Section id="outreach" num="5" title="You Are the Sender of Record">
        <P>
          When you link the desktop companion to your Microsoft Outlook
          installation and authorise CoherentConnect to dispatch outreach on your
          behalf, every email sent is sent <Strong>from your Outlook
          account</Strong> and <Strong>by you</Strong> as the legal sender of
          record. CoherentConnect is a tool that assists with drafting and
          delivery; it is not the sender, mailer, or commercial originator of the
          messages it dispatches for you.
        </P>
        <P>You acknowledge and agree that:</P>
        <Ul items={[
          "Final responsibility for the content, recipient selection, frequency, identification of the sender, opt-out mechanism, and legality of each message rests with you.",
          "You must comply with all applicable anti-spam, privacy, marketing, and electronic-communications laws, including (without limitation) the Information Technology Act, 2000 and the Digital Personal Data Protection Act, 2023 (India); the CAN-SPAM Act of 2003 (United States); the General Data Protection Regulation and the ePrivacy Directive (EU); the Privacy and Electronic Communications Regulations (UK); Canada's Anti-Spam Legislation (CASL); and equivalents in the recipient's jurisdiction.",
          "You are responsible for honouring opt-out requests promptly (within ten (10) business days under CAN-SPAM and equivalent statutes) and for not sending further commercial messages to a recipient who has unsubscribed.",
          "Recipient information may be derived from publicly available sources. You are responsible for ensuring that contacting any specific recipient is lawful in the relevant jurisdiction, that you have a lawful basis for processing recipient personal data, and, where required, that you provide a privacy notice on first contact.",
          "Auto-send can be paused or disabled at any time from Settings, and you must do so promptly if you become aware of any compliance issue.",
          "You will not use the Service to send messages to consumer (B2C) recipients unless you have an applicable lawful basis (for example, prior express consent where required).",
        ]} />
      </Section>

      <Section id="third-party" num="6" title="Third-Party Links and Sources">
        <P>
          The Service may link to or surface content from third-party websites,
          publications, social platforms, and APIs. We do not control and are not
          responsible for the content, availability, accuracy, or practices of those
          third parties. A reference or link does not imply endorsement.
        </P>
      </Section>

      <Section id="no-results" num="7" title="No Guarantee of Results">
        <P>
          We do not guarantee any specific business outcome from using the Service —
          including any specific number of leads, replies, meetings, opportunities, or
          revenue. Outreach performance depends on many factors outside our control,
          including your offering, market timing, segment, copy, deliverability, and
          recipient behaviour.
        </P>
      </Section>

      <Section id="availability" num="8" title="Service Availability">
        <P>
          We aim for high availability but do not guarantee uninterrupted, error-free,
          or secure operation. Maintenance windows, third-party outages (cloud, email
          providers, LLM APIs), network issues, and unforeseen incidents can cause
          delays or failures in dispatch, tracking, or signal updates. Where
          practicable, we will notify you in advance of planned downtime.
        </P>
      </Section>

      <Section id="liability" num="9" title="Limitation of Liability">
        <P>
          Subject to and without limiting the liability provisions in our{" "}
          <a href="/terms-and-conditions" style={{ color: "var(--accent)" }}>Terms and Conditions</a>,
          to the maximum extent permitted by applicable law we are not liable for any
          indirect, incidental, special, consequential, or punitive damages, or any
          loss of profits, revenue, data, goodwill, or business opportunity, arising
          out of or related to your reliance on anything the Service surfaces.
        </P>
        <P>Nothing in this Disclaimer limits any liability that cannot be limited by law.</P>
      </Section>

      <Section id="contact" num="10" title="Contact">
        <P>If anything in this Disclaimer is unclear, write to us:</P>
        <LegalContactCard />
      </Section>
    </LegalDocPage>
  )
}
