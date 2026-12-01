import { create } from 'zustand'

/** Planner selections (client-only until Phase 6 saves route plans). */
type PlannerState = {
  workspaceId: string | null
  warehouseId: string | null
  /** Delivery IDs in the order they were picked — the preview route follows it. */
  selected: string[]
  vehicleIds: string[]
  mode3d: boolean
  panelOpen: boolean
  reset: (workspaceId: string) => void
  setWarehouse: (id: string | null) => void
  toggleDelivery: (id: string) => void
  setSelected: (ids: string[]) => void
  toggleVehicle: (id: string) => void
  setMode3d: (on: boolean) => void
  setPanelOpen: (open: boolean) => void
}

const empty = { warehouseId: null, selected: [], vehicleIds: [], mode3d: false, panelOpen: true }

export const usePlannerStore = create<PlannerState>()((set) => ({
  workspaceId: null,
  ...empty,
  reset: (workspaceId) => set({ workspaceId, ...empty }),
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
  setMode3d: (mode3d) => set({ mode3d }),
  setPanelOpen: (panelOpen) => set({ panelOpen }),
}))
