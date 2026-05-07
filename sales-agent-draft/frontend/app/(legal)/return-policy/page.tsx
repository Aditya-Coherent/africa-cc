import type { Metadata } from "next"
import { LegalDocPage, type TocItem } from "@/components/legal/LegalDocPage"
import { Section, P, Ul, Strong, LegalContactCard } from "@/components/legal/prose"
import { CONTACT_EMAIL } from "@/lib/marketing-data"

export const metadata: Metadata = {
  title: "Return Policy — CoherentConnect",
  description: "Refund, cancellation, and return terms for CoherentConnect subscriptions and add-ons.",
}

const TOC: TocItem[] = [
  { id: "overview",       num: "1", title: "Overview" },
  { id: "cancellation",   num: "2", title: "Subscription Cancellations" },
  { id: "refund-window",  num: "3", title: "7-Day Refund Window" },
  { id: "non-refundable", num: "4", title: "What Is Not Refundable" },
  { id: "annual",         num: "5", title: "Annual Plans and Pro-rata" },
  { id: "enterprise",     num: "6", title: "Custom and Enterprise Plans" },
  { id: "process",        num: "7", title: "How to Request a Refund" },
  { id: "method",         num: "8", title: "Refund Method and Timing" },
  { id: "chargebacks",    num: "9", title: "Disputes and Chargebacks" },
  { id: "downgrade",      num: "10",title: "Plan Changes and Downgrades" },
  { id: "contact",        num: "11",title: "Contact" },
]

export default function ReturnPolicyPage() {
  return (
    <LegalDocPage
      title="Return Policy"
      toc={TOC}
      sidebarNote={
        <>
          <p style={{ margin: "0 0 4px", fontSize: 11, fontWeight: 600, color: "var(--text)" }}>Need a refund?</p>
          <p style={{ margin: 0, fontSize: 11.5, color: "var(--text-secondary)" }}>
            See Section 7 for the request process.
          </p>
        </>
      }
      intro={
        <>
          This Return Policy explains the cancellation and refund terms for paid
          CoherentConnect subscriptions. CoherentConnect is a digital subscription
          service — there is no physical product to return — so &ldquo;return&rdquo;
          here refers to ending your subscription and, where eligible, receiving a
          refund of fees paid. Read alongside our{" "}
          <a href="/terms-and-conditions" style={{ color: "var(--accent)" }}>Terms and Conditions</a>.
        </>
      }
    >
      <Section id="overview" num="1" title="Overview">
        <P>
          CoherentConnect is a software-as-a-service product billed in advance on a
          monthly or annual cycle. You can cancel at any time, and we offer a limited
          refund window for first-time purchases as described below. Outside that
          window, fees already paid for the current billing period are non-refundable
          except where required by applicable law (including statutory consumer-rights
          legislation that may grant a cooling-off period in certain jurisdictions).
        </P>
        <P>
          This Return Policy forms part of, and should be read together with, our{" "}
          <a href="/terms-and-conditions" style={{ color: "var(--accent)" }}>Terms and Conditions</a>.
          Defined terms used here have the meaning given in the Terms.
        </P>
      </Section>

      <Section id="cancellation" num="2" title="Subscription Cancellations">
        <P>
          You can cancel your subscription at any time from{" "}
          <Strong>Settings &rarr; Billing</Strong> inside the app, or by writing to{" "}
          <a href={`mailto:${CONTACT_EMAIL}`} style={{ color: "var(--accent)" }}>
            {CONTACT_EMAIL}
          </a>.
        </P>
        <P>When you cancel:</P>
        <Ul items={[
          "Your subscription remains active until the end of the current billing period.",
          "You will not be charged again at the next renewal date.",
          "You retain access to the Service until the period ends, after which your account moves to a read-only state.",
          "Your data is retained per the Privacy Policy — you can request earlier deletion at any time.",
        ]} />
      </Section>

      <Section id="refund-window" num="3" title="7-Day Refund Window">
        <P>
          New customers may request a full refund of their <Strong>first</Strong>{" "}
          subscription payment within <Strong>7 calendar days</Strong> of purchase,
          provided the account has not been used for substantive outreach in that
          period. &ldquo;Substantive use&rdquo; means dispatching emails through the
          Service or generating more than fifty leads from a paid pipeline run.
        </P>
        <P>
          The 7-day window applies only to the very first paid invoice on an account.
          It does not apply to renewals, plan upgrades, add-ons, or to any account
          that has previously held a paid plan.
        </P>
      </Section>

      <Section id="non-refundable" num="4" title="What Is Not Refundable">
        <P>The following are non-refundable:</P>
        <Ul items={[
          "Renewal payments after the first billing period (monthly or annual).",
          "Fees already paid for time elapsed in the current billing period.",
          "One-time add-ons or credits that have been used.",
          "Plans cancelled after the 7-day first-purchase refund window has closed.",
          "Fees attributable to substantive use of the Service (emails dispatched, pipelines run, contacts revealed) before the cancellation request.",
          "Charges arising from misuse, abuse, or breach of our Terms.",
          "Taxes, payment-processor fees, or currency-conversion fees imposed by your card issuer or bank.",
        ]} />
      </Section>

      <Section id="annual" num="5" title="Annual Plans and Pro-rata">
        <P>
          Annual plans are billed upfront for the full year at a discount versus the
          monthly rate. If you cancel an annual plan after the 7-day window:
        </P>
        <Ul items={[
          "Your access continues until the end of the annual term.",
          "We do not offer a pro-rata refund of unused months on an annual plan, except where required by applicable law.",
          "If you switch from annual to monthly billing, the change applies at the next renewal — we do not refund the difference between annual and monthly pricing for the term already paid.",
        ]} />
      </Section>

      <Section id="enterprise" num="6" title="Custom and Enterprise Plans">
        <P>
          Custom and Enterprise contracts are governed by the specific terms agreed
          in your order form or master services agreement, which take precedence over
          this Return Policy where they conflict. If your contract is silent on
          refunds, this Policy applies.
        </P>
      </Section>

      <Section id="process" num="7" title="How to Request a Refund">
        <P>To request a refund within the eligible window:</P>
        <Ul items={[
          <>Email <a href={`mailto:${CONTACT_EMAIL}`} style={{ color: "var(--accent)" }}>{CONTACT_EMAIL}</a> from the email address associated with your account.</>,
          <>Include your account email, the invoice or transaction ID, the date of purchase, and a brief reason for the refund (so we can improve).</>,
          <>We will acknowledge the request within <Strong>2 business days</Strong> and confirm whether it is eligible within <Strong>5 business days</Strong>.</>,
        ]} />
      </Section>

      <Section id="method" num="8" title="Refund Method and Timing">
        <P>
          Approved refunds are issued to the original payment method. Once we
          authorise the refund with our payment processor, the funds typically appear
          in your account within <Strong>5 to 10 business days</Strong>, though your
          card issuer or bank may take longer. Currency-conversion differences,
          payment-processor fees, and bank charges are not part of the refund.
        </P>
      </Section>

      <Section id="chargebacks" num="9" title="Disputes and Chargebacks">
        <P>
          If you have a billing concern, please contact us first at{" "}
          <a href={`mailto:${CONTACT_EMAIL}`} style={{ color: "var(--accent)" }}>
            {CONTACT_EMAIL}
          </a>{" "}
          — we resolve almost all issues quickly via email. Initiating a chargeback
          with your card issuer or bank before contacting us may result in your
          account being suspended while the dispute is investigated, and you remain
          liable for the disputed amount until the dispute is resolved.
        </P>
        <P>
          Chargebacks initiated in bad faith — including for services that were
          delivered as described and used by you — may result in permanent account
          termination, recovery of the disputed amount and any chargeback fees
          imposed on us by the card network, and referral to a collections agency to
          the extent permitted by applicable law.
        </P>
      </Section>

      <Section id="downgrade" num="10" title="Plan Changes and Downgrades">
        <P>
          You can upgrade or downgrade your plan at any time from{" "}
          <Strong>Settings &rarr; Billing</Strong>. Upgrades take effect immediately
          and we charge the pro-rata difference for the remainder of the current
          period. Downgrades take effect at the start of the next billing period —
          we do not refund the difference for time already paid at the higher tier.
        </P>
      </Section>

      <Section id="contact" num="11" title="Contact">
        <P>For refund requests or any billing question:</P>
        <LegalContactCard />
      </Section>
    </LegalDocPage>
  )
}
