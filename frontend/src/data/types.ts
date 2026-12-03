/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  metrics: string[]
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}

/** 归因业务联及其候选，业务联冻结领用时的预测。 */
export type AttributionCandidate = {
  '预测记录编号': number
  '案例编号': string
  '模型版本': string
  '预测类别': string
  '置信度': string | number
  status: string
  '候选状态': string
  '业务联编号': string
  '送审依据': boolean
}

export type AttributionSlip = {
  id: number
  '业务联编号': string
  '预测记录编号': number
  '案例编号': string
  '模型版本': string
  '原类别': string
  '复核人员': string
  '材料编号': string
  '附注': string
  '待补依据': string
  '送审时间': string
  status: string
  '候选'?: AttributionCandidate[]
}

export type AttributionClaimResult = {
  ok: boolean
  message: string
  entry: AttributionSlip | null
  claim?: AttributionSlip | null
  candidates?: AttributionCandidate[]
}

export type AttributionActionResult = ActionResult & {
  qualified?: boolean
  material_no?: string
  resume_token?: string
}
