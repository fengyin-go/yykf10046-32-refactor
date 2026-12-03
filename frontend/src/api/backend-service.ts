import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  AttributionActionResult,
  AttributionClaimResult,
  AttributionSlip,
  EntryRow,
  OverviewResult,
  PageResult,
} from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters)
  query.set('size', '200')
  const items: EntryRow[] = []
  for (let page = 1; ; page++) {
    query.set('page', String(page))
    const response = await request(`/api/${key}?${query}`)
    if (!response.ok) throw new Error('业务数据读取失败')
    const result: PageResult = await response.json()
    items.push(...result.items)
    if (!result.items.length || items.length >= result.total) {
      return { ...result, items, total: items.length }
    }
  }
}

export async function createEntry(
  key: string,
  values: Record<string, string>,
): Promise<ActionResult> {
  const response = await request(`/api/${key}`, {
    method: 'POST',
    body: JSON.stringify({ values }),
  })
  return await response.json()
}

export async function runAction(
  key: string,
  id: number,
  action: string,
): Promise<ActionResult> {
  const response = await request(`/api/${key}/${id}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action }),
  })
  return await response.json()
}

export async function downloadEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<void> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}/export?${query}`)
  if (!response.ok) throw new Error('业务数据导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${key}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export async function loadOverview(): Promise<OverviewResult> {
  const response = await request('/api/overview')
  if (!response.ok) throw new Error('运营概览读取失败')
  return await response.json()
}

// 归因业务联：领用、材料下载、补领和送审共用同一份归属核验。
export async function listAttributionSlips(): Promise<AttributionSlip[]> {
  const response = await request('/api/attribution')
  if (!response.ok) throw new Error('归因业务联读取失败')
  const result: PageResult = await response.json()
  return result.items as unknown as AttributionSlip[]
}

export async function claimPrediction(
  predictionId: number,
  reviewer = '',
): Promise<AttributionClaimResult> {
  const response = await request(`/api/prediction/${predictionId}/claim`, {
    method: 'POST',
    body: JSON.stringify({ 复核人员: reviewer }),
  })
  if (!response.ok) throw new Error('领用案件失败')
  return (await response.json()) as AttributionClaimResult
}

export async function acceptAttributionMaterial(
  slipId: number,
): Promise<AttributionActionResult> {
  const response = await request(`/api/attribution/${slipId}/material/accept`, {
    method: 'POST',
    body: JSON.stringify({}),
  })
  if (!response.ok) throw new Error('材料受理失败')
  return (await response.json()) as AttributionActionResult
}

export async function supplementAttribution(
  slipId: number,
  predictionId: number,
): Promise<AttributionActionResult> {
  const response = await request(`/api/attribution/${slipId}/supplement`, {
    method: 'POST',
    body: JSON.stringify({ 预测记录编号: predictionId }),
  })
  if (!response.ok) throw new Error('补领材料失败')
  return (await response.json()) as AttributionActionResult
}

export async function registerPendingBasis(
  slipId: number,
  basis: string,
): Promise<AttributionActionResult> {
  const response = await request(`/api/attribution/${slipId}/pending-basis`, {
    method: 'POST',
    body: JSON.stringify({ 待补依据: basis }),
  })
  if (!response.ok) throw new Error('登记待补依据失败')
  return (await response.json()) as AttributionActionResult
}

export async function submitAttribution(
  predictionId: number,
): Promise<AttributionActionResult> {
  const response = await request(`/api/prediction/${predictionId}/submit`, {
    method: 'POST',
    body: JSON.stringify({}),
  })
  if (!response.ok) throw new Error('送审失败')
  return (await response.json()) as AttributionActionResult
}

export async function downloadAttributionMaterial(
  slipId: number,
  slipNo: string,
): Promise<void> {
  const response = await request(`/api/attribution/${slipId}/material`)
  if (!response.ok) throw new Error('材料下载失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `${slipNo || 'attribution'}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}
