// SERVER COMPONENT — no "use client"
// Reads the encrypted httpOnly session cookie on the server only.
// Token and user claims never reach the browser.
import { auth0 } from "@/lib/auth0"
import { UserMenuClient } from "./UserMenuClient"

export async function UserMenu() {
  const session = await auth0.getSession()
  if (!session?.user) return null
  const { name, email, picture } = session.user
  const initials = name?.split(" ").map((n: string) => n[0]).join("").toUpperCase() ?? "?"

  return (
    <UserMenuClient
      name={name}
      email={email}
      picture={picture as string | undefined}
      initials={initials}
    />
  )
}
