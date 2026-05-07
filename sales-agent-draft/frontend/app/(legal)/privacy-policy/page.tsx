import type { Metadata } from "next"
import { LegalDocPage, type TocItem } from "@/components/legal/LegalDocPage"
import { Section, P, Ul, Ol, Strong, LegalContactCard } from "@/components/legal/prose"

export const metadata: Metadata = {
  title: "Privacy Policy — CoherentConnect",
  description: "How CoherentConnect collects, uses, and protects your data.",
}

const TOC: TocItem[] = [
  { id: "scope",          num: "1",  title: "Scope of this Policy" },
  { id: "data-we-collect",num: "2",  title: "Data We Collect" },
  { id: "how-we-use",     num: "3",  title: "How We Use Your Data" },
  { id: "desktop-client", num: "4",  title: "Desktop Client — Local Data Commitment" },
  { id: "outreach-data",  num: "5",  title: "Outreach Data and Outlook Access" },
  { id: "sub-processors", num: "6",  title: "Sub-processors and Third Parties" },
  { id: "cookies",        num: "7",  title: "Cookies and Local Storage" },
  { id: "retention",      num: "8",  title: "Data Storage and Retention" },
  { id: "security",       num: "9",  title: "Security" },
  { id: "your-rights",    num: "10", title: "Your Rights and Choices" },
  { id: "children",       num: "11", title: "Children's Privacy" },
  { id: "international",  num: "12", title: "International Transfers" },
  { id: "changes",        num: "13", title: "Changes to this Policy" },
  { id: "contact",        num: "14", title: "Contact" },
]

export default function PrivacyPolicyPage() {
  return (
    <LegalDocPage
      title="Privacy Policy"
      toc={TOC}
      sidebarNote={
        <>
          <p style={{ margin: "0 0 4px", fontSize: 11, fontWeight: 600, color: "var(--text)" }}>Privacy questions?</p>
          <p style={{ margin: 0, fontSize: 11.5, color: "var(--text-secondary)" }}>
            See Section 14 for contact details.
          </p>
        </>
      }
      intro={
        <>
          This Privacy Policy explains what data CoherentConnect (&ldquo;Company&rdquo;,
          &ldquo;we&rdquo;, &ldquo;us&rdquo;) collects when you use our web application,
          desktop companion client, and related services (the &ldquo;Service&rdquo;), how
          we use that data, who we share it with, and the choices you have. It applies
          to all users of CoherentConnect and should be read alongside our{" "}
          <a href="/terms-and-conditions" style={{ color: "var(--accent)" }}>Terms and Conditions</a>.
        </>
      }
    >
      <Section id="scope" num="1" title="Scope of this Policy">
        <P>
          This Policy covers personal data we collect from you when you (a) sign up
          for an account, (b) use the web application, (c) install the desktop
          companion client and link it to your Outlook installation, or (d) interact
          with our marketing site or support channels.
        </P>
        <P>
          Where you act on behalf of an organisation, references to &ldquo;you&rdquo;
          may also include that organisation. You are responsible for ensuring that
          anyone you invite to your workspace has notice of and accepts this Policy.
        </P>
      </Section>

      <Section id="data-we-collect" num="2" title="Data We Collect">
        <P>We collect the following categories of data:</P>
        <Ul items={[
          <><Strong>Account data.</Strong> Name, email address, organisation, password hash (for email/password accounts), and authentication identifiers from Google or other SSO providers when you sign in via those services.</>,
          <><Strong>Profile and product data.</Strong> The company description, product catalog, ICP definition, target industries, and any documents you upload to train the agent on your business.</>,
          <><Strong>Outreach data.</Strong> Recipient lists, drafted emails, scheduled sends, reply history, open and click events, and feedback you give on suggestions.</>,
          <><Strong>Outlook outreach data.</Strong> The desktop companion client reads from your local Microsoft Outlook installation only the data needed to place approved drafts, confirm dispatch, and match replies, read receipts, and bounces against outreach the agent has sent. See Section 4 for the full scope.</>,
          <><Strong>Usage data.</Strong> Pages visited, features used, run history, error logs, device type, browser, IP address, and approximate location derived from IP.</>,
          <><Strong>Billing data.</Strong> If you purchase a paid plan, our payment processor handles your card details directly. We receive transaction metadata (last four digits, country, status) but never the full card number.</>,
          <><Strong>Support data.</Strong> Messages you send to support, screenshots you attach, and any diagnostic information you choose to share.</>,
        ]} />
      </Section>

      <Section id="how-we-use" num="3" title="How We Use Your Data">
        <P>We use your data to:</P>
        <Ul items={[
          "Provide, operate, maintain, and improve the Service.",
          "Authenticate you, secure your account, prevent fraud and abuse, and enforce our Terms.",
          "Run the autonomous agent — discover signals, identify companies, generate emails, and dispatch outreach you have approved.",
          "Send service-related emails (receipts, security alerts, important account notices, and material policy changes).",
          "Respond to support requests and communicate updates about features you have asked about.",
          "Conduct internal analytics and research to understand product usage and improve features.",
          "Comply with legal obligations, respond to lawful requests by public authorities, and protect our rights.",
        ]} />
        <P>
          <Strong>Legal bases (where the GDPR or UK GDPR applies).</Strong> We process
          personal data on the following lawful bases:
        </P>
        <Ul items={[
          <><Strong>Performance of a contract</Strong> (Art. 6(1)(b)) — to provide the Service you have signed up for.</>,
          <><Strong>Legitimate interests</Strong> (Art. 6(1)(f)) — to secure and improve the Service, prevent abuse, conduct B2B outreach research from publicly available sources, and operate our business, balanced against your rights and interests.</>,
          <><Strong>Consent</Strong> (Art. 6(1)(a)) — for optional analytics cookies and any processing for which we ask your explicit permission. You may withdraw consent at any time without affecting the lawfulness of prior processing.</>,
          <><Strong>Legal obligation</Strong> (Art. 6(1)(c)) — to comply with tax, accounting, anti-money-laundering, and other regulatory requirements.</>,
        ]} />
        <P>
          <Strong>Automated decision-making and AI processing.</Strong> The Service uses
          large-language-model and machine-learning systems to score signals, suggest
          target companies, draft emails, and prioritise follow-ups. These outputs are
          recommendations — a human (you) approves what is sent unless you explicitly
          enable Auto-send for a defined campaign. We do not make decisions producing
          legal or similarly significant effects on data subjects without human review.
        </P>
        <P>
          <Strong>We do not sell your personal data, your User Content, or your
          recipient lists. Ever.</Strong> We do not use your User Content to train
          third-party foundation models, and we do not authorise our LLM sub-processors
          to use prompts or outputs derived from your account to train their public
          models.
        </P>
      </Section>

      <Section id="desktop-client" num="4" title="Desktop Client — Local Data Commitment">
        <P>
          The CoherentConnect desktop client is a thin Windows companion that
          connects to your Microsoft Outlook installation to dispatch outreach you
          have approved in the web app, and to detect replies, read receipts, and
          bounces for those specific outreaches. It is not a general-purpose agent
          or file scanner on your computer.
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
          <><Strong>It does not read messages in your Inbox unrelated to outreach the agent has sent.</Strong></>,
          <><Strong>It does not access your calendar, browsing history, or clipboard.</Strong></>,
          <><Strong>It does not access your microphone, camera, keystrokes, or screen contents.</Strong></>,
          <><Strong>It does not scan or interact with other applications</Strong> running on your machine.</>,
          <><Strong>It does not run a background data-collection process.</Strong> When the client is closed, no telemetry is silently transmitted.</>,
        ]} />
        <P>
          The only data that flows between the desktop client and our servers is
          (a) the outreach drafts, recipient list, and schedule we generated for
          your account; (b) reply, read-receipt, and bounce status for those
          specific outreaches; and (c) the Personal Access Token (PAT) you issued
          from the web app, used to authenticate the connection. You can revoke
          the PAT at any time from <Strong>Settings &rarr; Advanced &rarr; Desktop
          Client</Strong> in the web app, which immediately stops all sync.
        </P>
        <P>
          You can clear the local cache at any time from{" "}
          <Strong>Settings &rarr; Web Sync</Strong> in the desktop client. If a
          future version ever needs an additional permission for any reason, we
          will ask you in plain language, document the exact scope, and let you
          decline.
        </P>
      </Section>

      <Section id="outreach-data" num="5" title="Outreach Data and Outlook Access">
        <P>
          When you install the desktop companion client and link it to your
          Microsoft Outlook installation, you grant CoherentConnect permission to
          place approved drafts into Outlook and send them from your Outlook
          account on the schedule and within the limits you configure in the web
          app.
        </P>
        <P>We use Outlook access strictly to:</P>
        <Ul items={[
          "Dispatch the outreach drafts you have approved (or auto-approved via the Auto-send setting).",
          "Track delivery, replies, read receipts, and bounces for those specific messages so you can see what is working.",
          "Surface replies that come in to drafts the agent has sent, so it can suggest a follow-up.",
        ]} />
        <P>
          We do not read mail in your Outlook inbox that is unrelated to outreach
          the agent has sent. We do not scan your folders, archive, or contacts
          for marketing or analytics. You can revoke the desktop client&apos;s
          access at any time by deleting its Personal Access Token from{" "}
          <Strong>Settings &rarr; Advanced &rarr; Desktop Client</Strong> in the
          web app, which immediately stops all sync, sending, and tracking.
        </P>
      </Section>

      <Section id="sub-processors" num="6" title="Sub-processors and Third Parties">
        <P>
          We rely on a small set of trusted vendors to operate the Service. Each is
          bound by written confidentiality and data-processing obligations and
          receives only the data necessary for its role:
        </P>
        <Ul items={[
          <><Strong>Cloud hosting</Strong> — for application servers, databases, and object storage.</>,
          <><Strong>Outlook (on your machine)</Strong> — the desktop companion places drafts into and sends through your local Microsoft Outlook installation. We do not host or relay your outreach; it leaves your machine via Outlook directly. Transactional service-related email (receipts, security notices) is sent through a separate transactional-email vendor.</>,
          <><Strong>Large-language-model providers</Strong> — for signal analysis, lead scoring, and email drafting. Prompts and outputs may transit these providers under contractual confidentiality, and are not used to train their public models.</>,
          <><Strong>Authentication</Strong> — a managed identity platform and Google sign-in for web-app access.</>,
          <><Strong>Payment processing</Strong> — for handling card details on paid plans.</>,
          <><Strong>Analytics and error tracking</Strong> — for product analytics and crash reporting.</>,
        ]} />
        <P>
          We will publish an updated list on request. We never share recipient lists,
          drafts, or reply history with third parties for their own marketing use.
        </P>
      </Section>

      <Section id="cookies" num="7" title="Cookies and Local Storage">
        <P>
          We use cookies and similar local-storage mechanisms for (a) keeping you
          signed in, (b) remembering your preferences, and (c) basic product analytics
          to understand which features are used. Strictly necessary cookies cannot be
          turned off without breaking the Service. Optional analytics cookies can be
          declined where applicable law requires consent.
        </P>
      </Section>

      <Section id="retention" num="8" title="Data Storage and Retention">
        <P>
          We retain your data while your account is active and for a reasonable
          period thereafter to comply with legal obligations, resolve disputes, and
          enforce agreements.
        </P>
        <Ul items={[
          "Account and profile data — retained until you close your account, then deleted within 90 days unless legally required to retain longer.",
          "Outreach data — retained while your account is active and archived for 12 months after closure for audit and chargeback resolution.",
          "Backups — encrypted backups roll off automatically within 30 days; deletions you make are reflected in restorable backups within that window.",
          "Diagnostic logs — retained for up to 90 days, then aggregated or deleted.",
        ]} />
        <P>
          You may request earlier deletion at any time by writing to the address in
          Section 14, subject to legal retention requirements.
        </P>
      </Section>

      <Section id="security" num="9" title="Security">
        <P>
          We employ administrative, technical, and physical safeguards designed to
          protect your data, including:
        </P>
        <Ul items={[
          "TLS 1.2+ encryption for data in transit between you, the Service, and our sub-processors.",
          "Encryption at rest for databases and sensitive fields (Personal Access Tokens, password hashes).",
          "Role-based access control on internal systems and the principle of least privilege for employee access.",
          "Centralised secret management; no production credentials in source code or configuration files.",
          "Logging and monitoring of access to production systems, with periodic security reviews.",
          "Vendor due diligence and written data-processing agreements with sub-processors.",
        ]} />
        <P>
          <Strong>Breach notification.</Strong> No system is perfectly secure. If a
          security incident materially affects your personal data, we will notify you
          and the relevant supervisory authorities without undue delay and, where the
          GDPR applies, no later than seventy-two (72) hours after becoming aware of
          the breach, to the extent required by applicable law. Notice will describe
          the nature of the breach, the categories of data affected, the measures we
          have taken, and steps you can take to protect yourself.
        </P>
      </Section>

      <Section id="your-rights" num="10" title="Your Rights and Choices">
        <P>
          Depending on your jurisdiction (including the GDPR/UK GDPR for users in the
          EEA and UK, the DPDP Act, 2023 for users in India, and the CCPA/CPRA for
          residents of California), you may have the following rights:
        </P>
        <Ul items={[
          <><Strong>Access</Strong> — confirmation of whether we process your personal data and a copy of that data.</>,
          <><Strong>Rectification</Strong> — correction of inaccurate or incomplete data.</>,
          <><Strong>Erasure (&ldquo;right to be forgotten&rdquo;)</Strong> — deletion of your data, subject to legal retention requirements.</>,
          <><Strong>Restriction</Strong> — limitation of processing in certain circumstances.</>,
          <><Strong>Portability</Strong> — receipt of your data in a structured, commonly used, machine-readable format.</>,
          <><Strong>Objection</Strong> — objection to processing based on legitimate interests, including B2B prospecting, and to direct marketing.</>,
          <><Strong>Withdraw consent</Strong> — where processing is based on consent, withdrawal at any time without affecting prior lawful processing.</>,
          <><Strong>Lodge a complaint</Strong> — with a supervisory authority. EU users may complain to the data-protection authority of their member state; UK users to the ICO; Indian users to the Data Protection Board of India.</>,
          <><Strong>Non-discrimination</Strong> (CCPA) — we will not deny goods or services, charge a different price, or provide a different level of service because you exercised a privacy right.</>,
        ]} />
        <P>
          To exercise any of these rights, write to the contact in Section 14. We will
          verify your identity and respond within the timeframe required by the
          applicable law (no later than thirty (30) days under the GDPR, extendable by
          a further sixty (60) days for complex requests with notice). There is no
          charge for reasonable requests; manifestly unfounded or excessive requests
          may attract a reasonable fee or be refused.
        </P>
        <P>
          <Strong>Self-service controls.</Strong> You can edit your profile from
          Settings, revoke the desktop client&apos;s Personal Access Token at any
          time, export your outreach data on request, and close your account
          permanently from <Strong>Settings &rarr; Account</Strong>.
        </P>
      </Section>

      <Section id="children" num="11" title="Children's Privacy">
        <P>
          CoherentConnect is not directed at children under 18 and we do not
          knowingly collect personal data from children. If you believe a child has
          provided us with personal data, please contact us and we will delete it.
        </P>
      </Section>

      <Section id="international" num="12" title="International Transfers">
        <P>
          We are based in India and operate primarily on infrastructure located in
          India and the United States. If you access the Service from another
          jurisdiction, your data may be transferred to and processed in those
          locations. We rely on appropriate safeguards (such as standard contractual
          clauses or equivalent mechanisms) where required by applicable law.
        </P>
      </Section>

      <Section id="changes" num="13" title="Changes to this Policy">
        <P>
          We may update this Policy from time to time. If a change is material, we
          will notify you by email or via the Service before the change takes effect.
        </P>
      </Section>

      <Section id="contact" num="14" title="Contact">
        <P>For any privacy-related questions or to exercise any of your rights:</P>
        <LegalContactCard />
      </Section>
    </LegalDocPage>
  )
}
