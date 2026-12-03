/**
 * Friendly names for the API types generated from the backend's OpenAPI schema
 * (`npm run gen:api` regenerates schema.d.ts — never edit that file by hand).
 */
import type { components } from './schema'

type Schemas = components['schemas']

export type Role = Schemas['Role']
export type User = Schemas['UserOut']
export type Me = Schemas['MeOut']
export type Membership = Schemas['MembershipOut']
export type Workspace = Schemas['WorkspaceOut']
export type WorkspacePage = Schemas['Page_WorkspaceOut_']
export type WorkspaceCreate = Schemas['WorkspaceCreate']
export type WorkspaceUpdate = Schemas['WorkspaceUpdate']
export type WorkspaceSettings = Schemas['WorkspaceSettingsOut']
export type WorkspaceSettingsUpdate = Schemas['WorkspaceSettingsUpdate']
export type Member = Schemas['MemberOut']
export type Invitation = Schemas['InvitationOut']
export type InvitationCreate = Schemas['InvitationCreate']
export type InvitationCreated = Schemas['InvitationCreated']
export type LoginInput = Schemas['LoginIn']
export type RegisterInput = Schemas['RegisterIn']
export type ResetPasswordInput = Schemas['ResetPasswordIn']

// Fleet & deliveries (Phase 4)
export type Warehouse = Schemas['WarehouseOut']
export type WarehouseInput = Schemas['WarehouseIn']
export type WarehouseUpdate = Schemas['WarehouseUpdate']
export type Driver = Schemas['DriverOut']
export type DriverInput = Schemas['DriverIn']
export type DriverUpdate = Schemas['DriverUpdate']
export type Vehicle = Schemas['VehicleOut']
export type VehicleInput = Schemas['VehicleIn']
export type VehicleUpdate = Schemas['VehicleUpdate']
export type VehicleType = Schemas['VehicleType']
export type VehicleStatus = Schemas['VehicleStatus']
export type FuelType = Schemas['FuelType']
export type DriverStatus = Schemas['DriverStatus']
export type Delivery = Schemas['DeliveryOut']
export type DeliveryInput = Schemas['DeliveryIn']
export type DeliveryUpdate = Schemas['DeliveryUpdate']
export type DeliveryPage = Schemas['Page_DeliveryOut_']
export type DeliveryStatus = Schemas['DeliveryStatus']
export type DeliverySummary = Schemas['DeliverySummary']
export type Priority = Schemas['Priority']
export type LocationStatus = Schemas['LocationStatus']
export type GeoSource = Schemas['GeoSource']
export type StatusHistory = Schemas['StatusHistoryOut']
export type GeocodeCandidate = Schemas['CandidateOut']
export type GeocodeResult = Schemas['GeocodeOut']
export type LocateResult = Schemas['LocateOut']
export type CsvPreview = Schemas['CsvPreviewOut']
export type CsvImportResult = Schemas['CsvImportOut']
export type CsvRow = Schemas['CsvRowOut']

// Routing (Phase 5)
export type RoadAccess = Schemas['AccessOut']
export type StopAccess = Schemas['StopAccess']
export type RoutePreview = Schemas['PreviewOut']

// Phase 6 — route plans and optimization
export type RoutePlan = Schemas['PlanOut']
export type PlanInput = Schemas['PlanIn']
export type OptimizationJob = Schemas['JobOut']
export type PlanResults = Schemas['ResultsOut']
export type PlanRoute = Schemas['RouteOut']
export type UnassignedDelivery = Schemas['UnassignedOut']

// Phase 7a — dispatch
export type DriverRoute = Schemas['DriverRouteOut']
export type DriverStop = Schemas['DriverStopOut']
export type FailureReason = Schemas['FailureReason']

export type NotificationItem = Schemas['NotificationOut']
export type NotificationList = Schemas['NotificationListOut']
export type NotificationType = Schemas['NotificationType']
export type DeliveriesReport = Schemas['DeliveriesReport']
export type FleetReport = Schemas['FleetReport']
export type FleetRow = Schemas['FleetRow']
export type OptimizationReport = Schemas['OptimizationReport']
export type UsageReport = Schemas['UsageOut']
export type UsageToday = Schemas['UsageToday']
