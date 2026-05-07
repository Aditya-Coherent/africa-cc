"use client"
import { useEffect, useState } from "react"
import type { UserPlan, PlanUsage } from "@/lib/types"
import { usePipelineContext } from "@/contexts/pipeline-context"

let _inflight: Promise<UserPlan> | null = null

async function fetchPlan(): Promise<UserPlan> {
  const res = await fetch("/api/proxy/api/v1/billing/current", { cache: "no-store" })
  if (!res.ok) throw new Error("plan fetch failed")
  return res.json()
}

function getPlan(): Promise<UserPlan> {
  if (!_inflight) {
    _inflight = fetchPlan().finally(() => { _inflight = null })
  }
  return _inflight
}

/**
 * Fetches the authenticated user's current plan from the API.
 * Multiple components on the same page share a single in-flight request.
 * Returns null while loading.
 */
export function usePlan(): UserPlan | null {
  const [data, setData] = useState<UserPlan | null>(null)

  useEffect(() => {
    getPlan()
      .then(setData)
      .catch(() => setData(null))
  }, [])

  return data
}

/**
 * Fetches how many companies the user has processed this calendar month
 * and their plan limit. Used by the sidebar usage widget.
 * Returns null while loading.
 */
export function usePlanUsage(): PlanUsage | null {
  const [data, setData] = useState<PlanUsage | null>(null)
  // dataVersion bumps when pipeline events land — re-fetch usage so the sidebar
  // widget reflects newly-sent emails without a manual reload. No network call
  // on idle mounts because dataVersion only changes on SSE events.
  const { dataVersion } = usePipelineContext()

  useEffect(() => {
    fetch("/api/proxy/api/v1/billing/usage", { cache: "no-store" })
      .then(r => r.ok ? r.json() : null)
      .then(d => d && setData(d))
      .catch(() => {})
  }, [dataVersion])

  return data
}
