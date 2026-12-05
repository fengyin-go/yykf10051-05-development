import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type {
  ActionResult,
  DispatchResult,
  EntryRow,
  OverviewResult,
  PageResult,
  PlanReceipts,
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

export type DispatchRequest = {
  shift: string
  capacity: number
  planCode: string
  batchId?: string
  potholes: { code: string; bags: number }[]
}


export async function dispatchPotholes(input: DispatchRequest): Promise<DispatchResult> {
  const response = await request('/api/pothole/dispatch', {
    method: 'POST',
    body: JSON.stringify({
      values: {
        班次: input.shift,
        本车袋数: input.capacity,
        批次号: input.batchId,
        方案编号: input.planCode,
        坑槽: input.potholes.map((item) => ({ 坑槽编号: item.code, 袋数: item.bags })),
      },
    }),
  })
  if (!response.ok) throw new Error(`派工失败：接口返回 ${response.status}`)
  const result = await response.json()
  const dispatch = result.dispatch ?? ({} as Partial<DispatchResult>)
  return { ...dispatch, ok: Boolean(result.ok), message: String(result.message) } as DispatchResult
}

export async function loadPlanReceipts(planId: number): Promise<PlanReceipts> {
  const response = await request(`/api/repair/${planId}/receipts`)
  if (!response.ok) throw new Error('派工回执读取失败')
  return await response.json()
}

export async function registerPlanReceipts(planId: number): Promise<ActionResult> {
  const response = await request(`/api/repair/${planId}/dispatch-receipt`, {
    method: 'POST',
    body: JSON.stringify({ values: {} }),
  })
  return await response.json()
}
