import type { Metadata } from "next"
import Link from "next/link"
import { SiteFooter } from "@/components/ui/site-footer"
import { OpenAppNavButton } from "@/components/ui/open-app-button"

export const metadata: Metadata = {
  title: "Terms and Conditions — CoherentConnect",
  description: "Terms and Conditions governing your access to and use of CoherentConnect.",
}

const LAST_UPDATED = "2026-04-21"

const SECTIONS = [
  { id: "service",           num: "1",  title: "The Service" },
  { id: "eligibility",       num: "2",  title: "Eligibility & Account" },
  { id: "acceptable-use",    num: "3",  title: "Acceptable Use" },
  { id: "desktop-privacy",   num: "4",  title: "Desktop Client — Local Data & Privacy Commitment" },
  { id: "user-content",      num: "5",  title: "User Content and Data" },
  { id: "outreach",          num: "6",  title: "Outreach and Email Sending" },
  { id: "third-party",       num: "7",  title: "Third-Party Services" },
  { id: "ip",                num: "8",  title: "Intellectual Property" },
  { id: "feedback",          num: "9",  title: "Feedback" },
  { id: "fees",              num: "10", title: "Fees and Subscriptions" },
  { id: "termination",       num: "11", title: "Termination" },
  { id: "disclaimers",       num: "12", title: "Disclaimers" },
  { id: "liability",         num: "13", title: "Limitation of Liability" },
  { id: "indemnification",   num: "14", title: "Indemnification" },
  { id: "governing-law",     num: "15", title: "Governing Law and Jurisdiction" },
  { id: "modifications",     num: "16", title: "Modifications" },
  { id: "miscellaneous",     num: "17", title: "Miscellaneous" },
  { id: "contact",           num: "18", title: "Contact" },
]

function Section({ id, num, title, children }: {
  id: string; num: string; title: string; children: React.ReactNode
}) {
  return (
    <section id={id} style={{ marginBottom: 48, scrollMarginTop: 96 }}>
      <div style={{ display: "flex", alignItems: "baseline", gap: 10, marginBottom: 14 }}>
        <span style={{
          fontSize: 11, fontWeight: 700, letterSpacing: "0.06em",
          color: "var(--accent)", minWidth: 22, fontVariantNumeric: "tabular-nums",
        }}>{num}.</span>
        <h2 style={{
          margin: 0,
          fontSize: 18, fontWeight: 700,
          color: "var(--text)", letterSpacing: "-0.01em",
        }}>{title}</h2>
      </div>
      <div style={{ paddingLeft: 32 }}>{children}</div>
      <div style={{ marginTop: 40, height: 1, background: "var(--border)" }} />
    </section>
  )
}

function P({ children }: { children: React.ReactNode }) {
  return (
    <p style={{
      margin: "0 0 14px",
      fontSize: 14, lineHeight: 1.75,
      color: "var(--text-secondary)",
    }}>{children}</p>
  )
}

function Ul({ items }: { items: React.ReactNode[] }) {
  return (
    <ul style={{ margin: "0 0 14px", padding: "0 0 0 18px", display: "flex", flexDirection: "column", gap: 6 }}>
      {items.map((item, i) => (
        <li key={i} style={{ fontSize: 14, lineHeight: 1.7, color: "var(--text-secondary)" }}>{item}</li>
      ))}
    </ul>
  )
}

function Ol({ items }: { items: React.ReactNode[] }) {
  return (
    <ol style={{ margin: "0 0 14px", padding: "0 0 0 20px", display: "flex", flexDirection: "column", gap: 8 }}>
      {items.map((item, i) => (
        <li key={i} style={{ fontSize: 14, lineHeight: 1.7, color: "var(--text-secondary)" }}>{item}</li>
      ))}
    </ol>
  )
}

function Strong({ children }: { children: React.ReactNode }) {
  return <strong style={{ fontWeight: 600, color: "var(--text)" }}>{children}</strong>
}

export default async function TermsPage() {
  return (
    <div style={{ background: "var(--bg)", minHeight: "100vh", fontFamily: "var(--font-sans)" }}>

      <style>{`
        .toc-link { transition: background 120ms, color 120ms; }
        .toc-link:hover { background: var(--surface-raised) !important; color: var(--text) !important; }
        .legal-toc-mobile { display: none; }
        @media (max-width: 768px) {
          .legal-grid { grid-template-columns: 1fr !important; gap: 0 !important; }
          .legal-sidebar { display: none !important; }
          .legal-toc-mobile { display: block !important; margin-bottom: 32px; }
          .legal-toc-mobile summary {
            cursor: pointer; list-style: none; display: flex; align-items: center;
            justify-content: space-between; padding: 12px 14px;
            border-radius: 8px; border: 1px solid var(--border);
            background: var(--surface); font-size: 12px; font-weight: 700;
            letter-spacing: 0.06em; color: var(--text-muted); text-transform: uppercase;
            user-select: none;
          }
          .legal-toc-mobile summary::-webkit-details-marker { display: none; }
          .legal-toc-mobile summary::after { content: "▾"; font-size: 14px; color: var(--accent); }
          .legal-toc-mobile[open] summary::after { content: "▴"; }
          .legal-toc-mobile ol {
            margin: 6px 0 0; padding: 0; list-style: none;
            border: 1px solid var(--border); border-radius: 8px;
            background: var(--surface); overflow: hidden;
          }
          .legal-toc-mobile ol li a {
            display: flex; align-items: baseline; gap: 7px;
            padding: 9px 14px; font-size: 13px; color: var(--text-secondary);
            text-decoration: none; border-bottom: 1px solid var(--border);
          }
          .legal-toc-mobile ol li:last-child a { border-bottom: none; }
        }
      `}</style>

      {/* ── Nav ─────────────────────────────────────────────────────────── */}
      <nav style={{
        position: "sticky", top: 0, zIndex: 50,
        display: "flex", alignItems: "center", justifyContent: "space-between",
        padding: "14px clamp(24px, 5vw, 64px)",
        background: "var(--nav-bg)", backdropFilter: "blur(14px)",
        borderBottom: "1px solid var(--border)",
      }}>
        <Link href="/" style={{ display: "flex", alignItems: "center", gap: 8, textDecoration: "none" }}>
          <img src="/cc-logo.png" alt="CoherentConnect" width={40} height={40} style={{ flexShrink: 0, display: "block", objectFit: "contain" }} />
          <span className="font-display" style={{ fontSize: 15 }}>
            <span style={{ color: "var(--text)" }}>Coherent</span>
            <span style={{ color: "var(--accent)" }}>Connect</span>
          </span>
        </Link>
        <div style={{ display: "flex", alignItems: "center", gap: 20 }}>
          <Link href="/pricing" style={{ fontSize: 13, color: "var(--text-secondary)", textDecoration: "none" }}>Pricing</Link>
          <OpenAppNavButton />
        </div>
      </nav>

      {/* ── Hero ─────────────────────────────────────────────────────────── */}
      <div style={{
        borderBottom: "1px solid var(--border)",
        padding: "52px clamp(24px, 5vw, 64px) 40px",
      }}>
        <div style={{ maxWidth: 960, margin: "0 auto" }}>
          <p style={{
            margin: "0 0 10px",
            fontSize: 11, fontWeight: 700, letterSpacing: "0.12em",
            color: "var(--accent)", textTransform: "uppercase",
          }}>Legal</p>
          <h1 className="font-display" style={{
            margin: "0 0 14px",
            fontSize: "clamp(30px, 4vw, 46px)",
            color: "var(--text)", lineHeight: 1.1, letterSpacing: "-0.02em",
          }}>
            Terms and Conditions
          </h1>
          <div style={{ display: "flex", gap: 28, flexWrap: "wrap", marginBottom: 16 }}>
            <span style={{ fontSize: 13, color: "var(--text-muted)" }}>
              Last updated: <span style={{ color: "var(--text-secondary)", fontWeight: 500 }}>{LAST_UPDATED}</span>
            </span>
          </div>
          <p style={{
            margin: 0,
            fontSize: 14, color: "var(--text-secondary)",
            maxWidth: 680, lineHeight: 1.75,
          }}>
            These Terms and Conditions (&ldquo;Terms&rdquo;) govern your access to and use of the
            CoherentConnect web application, desktop companion client, associated APIs,
            and any related services (together, the &ldquo;Service&rdquo;) provided by Coherent
            Market Insights (&ldquo;Company&rdquo;, &ldquo;we&rdquo;, &ldquo;us&rdquo;, or &ldquo;our&rdquo;). By creating an account,
            installing the desktop client, or otherwise using the Service, you (&ldquo;User&rdquo;,
            &ldquo;you&rdquo;) agree to be bound by these Terms. If you do not agree, do not use the
            Service.
          </p>
        </div>
      </div>

      {/* ── Body ─────────────────────────────────────────────────────────── */}
      <div className="legal-grid" style={{
        maxWidth: 1060, margin: "0 auto",
        display: "grid",
        gridTemplateColumns: "220px 1fr",
        gap: "0 56px",
        padding: "52px clamp(24px, 5vw, 64px) 96px",
        alignItems: "start",
      }}>

        {/* Sticky sidebar TOC */}
        <aside className="legal-sidebar" style={{ position: "sticky", top: 80 }}>
          <p style={{
            margin: "0 0 10px",
            fontSize: 10, fontWeight: 700, letterSpacing: "0.1em",
            color: "var(--text-xmuted)", textTransform: "uppercase",
          }}>On this page</p>
          <ol style={{ margin: 0, padding: 0, listStyle: "none", display: "flex", flexDirection: "column", gap: 1 }}>
            {SECTIONS.map(({ id, num, title }) => (
              <li key={id}>
                <a
                  href={`#${id}`}
                  className="toc-link"
                  style={{
                    display: "flex", alignItems: "baseline", gap: 7,
                    padding: "5px 8px", borderRadius: 6,
                    fontSize: 12.5, lineHeight: 1.45,
                    color: "var(--text-secondary)", textDecoration: "none",
                  }}
                >
                  <span style={{
                    minWidth: 20, fontSize: 10.5,
                    color: "var(--text-xmuted)",
                    fontVariantNumeric: "tabular-nums", flexShrink: 0,
                  }}>{num}.</span>
                  {title}
                </a>
              </li>
            ))}
          </ol>

          <div style={{
            marginTop: 24, padding: "14px",
            borderRadius: 8, border: "1px solid var(--border)",
            background: "var(--surface)",
          }}>
            <p style={{ margin: "0 0 4px", fontSize: 11, fontWeight: 600, color: "var(--text)" }}>Questions?</p>
            <p style={{ margin: 0, fontSize: 11.5, color: "var(--text-secondary)" }}>
              See Section 18 for contact details.
            </p>
          </div>
        </aside>

        {/* Main prose */}
        <main style={{ minWidth: 0 }}>

          {/* Mobile collapsible TOC */}
          <details className="legal-toc-mobile">
            <summary>On this page</summary>
            <ol>
              {SECTIONS.map(({ id, num, title }) => (
                <li key={id}>
                  <a href={`#${id}`}>
                    <span style={{ minWidth: 20, fontSize: 11, color: "var(--text-xmuted)", fontVariantNumeric: "tabular-nums", flexShrink: 0 }}>{num}.</span>
                    {title}
                  </a>
                </li>
              ))}
            </ol>
          </details>

          {/* 1 */}
          <Section id="service" num="1" title="The Service">
            <P>
              CoherentConnect is an always-on B2B outreach agent. It identifies relevant
              companies for your business, surfaces the stakeholders inside those
              companies, drafts personalised emails, and, when authorised by you,
              dispatches and follows up on those emails on a schedule.
            </P>
            <P>
              We reserve the right to change, suspend, or discontinue any part of the
              Service at any time, with reasonable notice where practicable.
            </P>
          </Section>

          {/* 2 */}
          <Section id="eligibility" num="2" title="Eligibility & Account">
            <P>
              You must be at least 18 years of age and legally competent to enter into a
              binding contract. You are responsible for (a) keeping your login credentials
              confidential, (b) all activity under your account, and (c) notifying us
              promptly of any unauthorised access.
            </P>
            <P>
              One account is intended for a single user unless you are using a team or
              workspace feature where additional members have been explicitly invited by
              the account owner.
            </P>
          </Section>

          {/* 3 */}
          <Section id="acceptable-use" num="3" title="Acceptable Use">
            <P>You agree not to:</P>
            <Ul items={[
              "Use the Service to send unsolicited bulk email in violation of applicable anti-spam law (including, where applicable, the Indian IT Act, CAN-SPAM, GDPR, and equivalent laws in your or the recipient's jurisdiction).",
              "Impersonate another person or misrepresent your affiliation with a company or product.",
              "Send content that is unlawful, defamatory, harassing, fraudulent, or infringing.",
              "Attempt to reverse-engineer, decompile, or derive the source code of the Service, or bypass any security mechanism.",
              "Scrape, harvest, or otherwise extract data from the Service beyond the uses we expose through the user interface and APIs.",
              "Use the Service to build a competing product.",
            ]} />
            <P>
              You are solely responsible for ensuring that your outbound communications
              comply with the laws of your jurisdiction and the recipient&apos;s jurisdiction.
            </P>
          </Section>

          {/* 4 */}
          <Section id="desktop-privacy" num="4" title="Desktop Client — Local Data & Privacy Commitment">
            <P>This section is material and intentionally emphatic.</P>
            <P>
              <Strong>The CoherentConnect desktop client does NOT access, collect, read,
              transmit, or share any information from your local computer beyond the data
              you have already created inside CoherentConnect itself.</Strong> Specifically, the
              desktop client:
            </P>
            <Ol items={[
              <><Strong>Does not read your files, documents, folders, or storage media.</Strong></>,
              <><Strong>Does not read your email mailbox, contacts, calendar, browsing history, or clipboard.</Strong></>,
              <><Strong>Does not access your microphone, camera, keystrokes, screen contents, or any system-level resource other than what is needed to display and sync your CoherentConnect outreach queue.</Strong></>,
              <><Strong>Does not scan other applications running on your machine.</Strong></>,
              <><Strong>Does not upload files from your computer to our servers.</Strong></>,
            ]} />
            <P>
              The only data that flows between the desktop client and our servers is (a)
              the outreach drafts, recipient list, and schedule generated inside
              CoherentConnect for your account, and (b) authentication tokens needed to
              verify that the connected account is yours.
            </P>
            <P>
              The desktop client caches the active queue locally so you can review it
              offline. You can clear this cache at any time from the client&apos;s Settings
              menu, and the cache is automatically wiped when you sign out.
            </P>
            <P>
              We do not and will not use the desktop client as a channel to exfiltrate,
              analyse, or monetise any content on your computer. If we ever need to
              request additional permissions on your machine for a new feature, we will
              ask you explicitly and document the exact scope of the request before
              enabling it.
            </P>
          </Section>

          {/* 5 */}
          <Section id="user-content" num="5" title="User Content and Data">
            <P>
              &ldquo;User Content&rdquo; means any data you upload, input, or generate inside the
              Service — including your company profile, product catalog, uploaded
              documents, target industries, drafts, and reply history.
            </P>
            <P>
              You retain all ownership of your User Content. You grant us a limited,
              worldwide, non-exclusive, royalty-free licence to host, store, process, and
              display your User Content solely to the extent necessary to provide the
              Service to you.
            </P>
            <P>
              We do not sell your User Content. We do not share your drafts, recipient
              lists, or reply history with other Users or third parties, except:
            </P>
            <Ul items={[
              "With third-party providers we use to operate the Service (for example, email delivery providers, data enrichment partners, and cloud infrastructure), strictly under written confidentiality obligations and only to the extent necessary;",
              "Where legally compelled by a valid order from a court of competent jurisdiction; or",
              "To protect the rights, property, or safety of the Company, our users, or the public.",
            ]} />
            <P>
              We retain your data while your account is active and for a reasonable
              period thereafter to comply with legal obligations, resolve disputes, and
              enforce agreements. You may request deletion at any time by writing to the
              address in Section 18.
            </P>
          </Section>

          {/* 6 */}
          <Section id="outreach" num="6" title="Outreach and Email Sending">
            <P>
              If you connect a Gmail, Outlook, or other email provider to let the agent
              send on your behalf, you explicitly authorise the Service to dispatch
              messages from your connected account in accordance with the schedule and
              drafts you have approved (or auto-approved via the Auto-send setting).
            </P>
            <P>You acknowledge that:</P>
            <Ul items={[
              "You are the sender of record for every email the Service dispatches from your account.",
              "The Service is a tool that assists in drafting and delivery; final responsibility for the content, recipient selection, and legality of each message rests with you.",
              "The agent may derive recipient information from publicly available sources. You are responsible for ensuring that your outreach to any specific recipient complies with applicable privacy and anti-spam law.",
            ]} />
            <P>You may pause or disable auto-send at any time from Settings.</P>
          </Section>

          {/* 7 */}
          <Section id="third-party" num="7" title="Third-Party Services">
            <P>
              The Service relies on third-party services (cloud infrastructure, email
              providers, data enrichment sources, LLM providers, payment processors). Your
              use of those services is subject to their own terms. We are not responsible
              for the availability, accuracy, or conduct of third-party services, but we
              choose partners with reasonable care.
            </P>
          </Section>

          {/* 8 */}
          <Section id="ip" num="8" title="Intellectual Property">
            <P>
              The Service, including its software, design, and content that we create
              (excluding User Content), is owned by the Company and its licensors and is
              protected by intellectual property law. Nothing in these Terms transfers any
              ownership in the Service to you. You receive a limited, revocable,
              non-transferable, non-exclusive licence to use the Service for its intended
              purpose during the term of your subscription or trial.
            </P>
          </Section>

          {/* 9 */}
          <Section id="feedback" num="9" title="Feedback">
            <P>
              If you send us suggestions, ideas, or feedback, you grant us a perpetual,
              irrevocable, worldwide, royalty-free licence to use that feedback for any
              purpose, without any obligation to you.
            </P>
          </Section>

          {/* 10 */}
          <Section id="fees" num="10" title="Fees and Subscriptions">
            <P>
              Some features of the Service may require a paid subscription. Pricing,
              billing cycle, and payment terms will be disclosed to you before you commit
              to any paid plan. All fees are exclusive of applicable taxes unless stated
              otherwise and are non-refundable except where expressly stated or required
              by law.
            </P>
            <P>
              We may change pricing with reasonable advance notice. Changes will not apply
              retroactively to a billing period already paid for.
            </P>
          </Section>

          {/* 11 */}
          <Section id="termination" num="11" title="Termination">
            <P>
              You may close your account at any time from the dashboard or by writing to
              support. We may suspend or terminate your access, with or without notice,
              if you breach these Terms, abuse the Service, or engage in conduct that
              exposes us or other Users to harm or legal risk.
            </P>
            <P>
              On termination: we will stop providing the Service, your scheduled sends
              will be cancelled, and we will delete or anonymise your User Content after
              a reasonable retention period, subject to legal obligations.
            </P>
            <P>
              Sections that by their nature should survive termination (including 4, 5,
              8, 12, 13, 15, and 17) shall survive.
            </P>
          </Section>

          {/* 12 */}
          <Section id="disclaimers" num="12" title="Disclaimers">
            <P>
              The Service is provided <Strong>&ldquo;as is&rdquo; and &ldquo;as available&rdquo;</Strong>. To the maximum
              extent permitted by law, we disclaim all warranties, express or implied,
              including warranties of merchantability, fitness for a particular purpose,
              and non-infringement. We do not warrant that the Service will be
              uninterrupted, error-free, or that any information surfaced by the agent
              (including trigger events, contact details, or market signals) will be
              accurate or current. You are responsible for verifying facts that matter
              to your business decisions.
            </P>
          </Section>

          {/* 13 */}
          <Section id="liability" num="13" title="Limitation of Liability">
            <P>
              To the maximum extent permitted by applicable law, in no event shall the
              Company, its affiliates, officers, employees, or agents be liable for any
              indirect, incidental, special, consequential, or punitive damages, or any
              loss of profits, revenue, data, goodwill, or business opportunity, arising
              out of or related to the Service, whether based in contract, tort
              (including negligence), statute, or otherwise, even if advised of the
              possibility of such damages.
            </P>
            <P>
              Our total aggregate liability to you for all claims arising out of or
              related to the Service shall not exceed the greater of (a) the amount you
              have paid us for the Service in the 12 months preceding the claim, or
              (b) INR 10,000.
            </P>
            <P>Nothing in these Terms limits any liability that cannot be limited by law.</P>
          </Section>

          {/* 14 */}
          <Section id="indemnification" num="14" title="Indemnification">
            <P>
              You agree to defend, indemnify, and hold harmless the Company and its
              affiliates from any claim, damage, liability, cost, or expense (including
              reasonable legal fees) arising out of or related to (a) your use of the
              Service, (b) your User Content, (c) the emails sent from your account,
              (d) your breach of these Terms, or (e) your violation of any applicable
              law or third-party right.
            </P>
          </Section>

          {/* 15 */}
          <Section id="governing-law" num="15" title="Governing Law and Jurisdiction">
            <P>
              These Terms and any dispute arising out of or in connection with them or
              the Service shall be governed by and construed in accordance with the laws
              of the Republic of India, without regard to its conflict-of-law
              principles.
            </P>
            <P>
              <Strong>The courts of Pune, Maharashtra, India shall have exclusive jurisdiction
              over any dispute, claim, or matter arising out of or relating to these
              Terms or your use of the Service, and you and the Company hereby submit to
              the exclusive jurisdiction and venue of those courts.</Strong>
            </P>
          </Section>

          {/* 16 */}
          <Section id="modifications" num="16" title="Modifications">
            <P>
              We may update these Terms from time to time. If a change is material, we
              will notify you by email or via the Service before the change takes
              effect. Your continued use of the Service after the effective date of the
              updated Terms constitutes your acceptance of them. If you do not agree to
              a material change, your sole remedy is to stop using the Service and close
              your account.
            </P>
          </Section>

          {/* 17 */}
          <Section id="miscellaneous" num="17" title="Miscellaneous">
            <Ul items={[
              <><Strong>Entire Agreement.</Strong> These Terms, together with any other policies we publish (for example, a Privacy Policy or Acceptable Use Policy), constitute the entire agreement between you and the Company regarding the Service.</>,
              <><Strong>Severability.</Strong> If any provision of these Terms is held unenforceable, the remaining provisions shall continue in full force.</>,
              <><Strong>No Waiver.</Strong> Our failure to enforce any provision is not a waiver of our right to do so later.</>,
              <><Strong>Assignment.</Strong> You may not assign these Terms without our prior written consent. We may assign these Terms to an affiliate or to a successor in connection with a merger, acquisition, or sale of assets.</>,
              <><Strong>Notices.</Strong> Notices to you will be sent to the email address associated with your account. Notices to us must be sent to the address below.</>,
            ]} />
          </Section>

          {/* 18 */}
          <Section id="contact" num="18" title="Contact">
            <P>For any questions about these Terms or the Service:</P>
            <div style={{
              marginTop: 4, padding: "20px 24px",
              borderRadius: 10, border: "1px solid var(--border)",
              background: "var(--surface)",
            }}>
              <p style={{ margin: "0 0 2px", fontSize: 14, fontWeight: 600, color: "var(--text)" }}>
                Coherent Market Insights
              </p>
              <p style={{ margin: "0 0 10px", fontSize: 13, color: "var(--text-muted)" }}>
                Pune, Maharashtra, India
              </p>
              <p style={{ margin: 0, fontSize: 13, color: "var(--text-secondary)" }}>
                Email: support contact to be inserted
              </p>
            </div>
            <p style={{ margin: "20px 0 0", fontSize: 14, lineHeight: 1.75, color: "var(--text-secondary)", fontStyle: "italic" }}>
              These Terms are intended to be read in plain English alongside any
              Privacy Policy and Acceptable Use Policy we publish. We recommend you
              retain a copy for your records.
            </p>
          </Section>

          {/* Bottom nav */}
          <div style={{
            display: "flex", alignItems: "center", justifyContent: "space-between",
            flexWrap: "wrap", gap: 12, paddingTop: 8,
          }}>
            <Link href="/" style={{ fontSize: 13, color: "var(--text-muted)", textDecoration: "none" }}>
              ← Back to home
            </Link>
            <div style={{ display: "flex", gap: 20 }}>
              <Link href="/pricing" style={{ fontSize: 13, color: "var(--text-secondary)", textDecoration: "none" }}>Pricing</Link>
              <OpenAppNavButton variant="link" />
            </div>
          </div>

        </main>
      </div>

      <SiteFooter />
    </div>
  )
}
