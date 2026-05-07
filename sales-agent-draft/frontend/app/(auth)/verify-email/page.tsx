import { redirect } from "next/navigation"
import { auth0 } from "@/lib/auth0"
import VerifyEmailClient from "./client"

export const dynamic = "force-dynamic"

export default async function VerifyEmailPage() {
  const session = await auth0.getSession()
  if (!session?.user) redirect("/login")

  // If a verified user lands here, send them onward. Otherwise (false OR
  // missing claim) keep them on the gate page.
  if (session.user.email_verified === true) redirect("/dashboard")

  return <VerifyEmailClient email={session.user.email ?? ""} />
}
