import { create } from 'zustand'
import type { RoutePlan } from '@/lib/api/types'

export type Objective = RoutePlan['objective']

export type ResultView = 'optimized' | 'baseline'

/** Planner selections. Saved to a route plan when you press Optimize. */
type PlannerState = {
  workspaceId: string | null
  /** The saved plan these selections belong to, once optimized at least once. */
  planId: string | null
  warehouseId: string | null
  /** Delivery IDs in the order they were picked — the preview route and baseline follow it. */
  selected: string[]
  vehicleIds: string[]
  allowDrops: boolean
  /** The day the routes run (YYYY-MM-DD); null = today in the workspace zone. */
  planDate: string | null
  objective: Objective
  view: ResultView
  mode3d: boolean
  panelOpen: boolean
  reset: (workspaceId: string) => void
  hydrate: (plan: RoutePlan) => void
  setPlanId: (id: string | null) => void
  setWarehouse: (id: string | null) => void
  toggleDelivery: (id: string) => void
  setSelected: (ids: string[]) => void
  toggleVehicle: (id: string) => void
  setAllowDrops: (on: boolean) => void
  setPlanDate: (date: string) => void
  setObjective: (objective: Objective) => void
  setView: (view: ResultView) => void
  setMode3d: (on: boolean) => void
  setPanelOpen: (open: boolean) => void
}

const empty = {
  planId: null,
  warehouseId: null,
  selected: [],
  vehicleIds: [],
  allowDrops: false,
  planDate: null,
  objective: 'distance' as Objective,
  view: 'optimized' as ResultView,
  mode3d: false,
  panelOpen: true,
}

export const usePlannerStore = create<PlannerState>()((set) => ({
  workspaceId: null,
  ...empty,
  reset: (workspaceId) => set({ workspaceId, ...empty }),
  hydrate: (plan) =>
    set({
      planId: plan.id,
      warehouseId: plan.warehouse_id,
      selected: plan.delivery_ids,
      vehicleIds: plan.vehicle_ids,
      allowDrops: plan.allow_drops,
      planDate: plan.plan_date ?? null,
      objective: plan.objective,
      view: 'optimized',
    }),
  setPlanId: (planId) => set({ planId }),
  setWarehouse: (warehouseId) => set({ warehouseId }),
  toggleDelivery: (id) =>
    set((s) => ({
      selected: s.selected.includes(id) ? s.selected.filter((x) => x !== id) : [...s.selected, id],
    })),
  setSelected: (selected) => set({ selected }),
  toggleVehicle: (id) =>
    set((s) => ({
      vehicleIds: s.vehicleIds.includes(id) ? s.vehicleIds.filter((x) => x !== id) : [...s.vehicleIds, id],
    })),
  setAllowDrops: (allowDrops) => set({ allowDrops }),
  setPlanDate: (planDate) => set({ planDate }),
  setObjective: (objective) => set({ objective }),
  setView: (view) => set({ view }),
  setMode3d: (mode3d) => set({ mode3d }),
  setPanelOpen: (panelOpen) => set({ panelOpen }),
}))
