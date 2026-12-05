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
  dispatch?: {
    label: string
    /** 本页勾选记录时可读取的字段，用于预填派工表单。 */
    defaults: { pothole: string; bags: string; closure: string }
    capacityDefault: number
    /** 派工结果回写方案所在模块，便于从派工页直接继续办方案。 */
    resultModule?: string
  }
  /** 本模块记录可以展示逐坑派工回执面板。 */
  receiptEntry?: boolean
}

export type DispatchDetail = {
  '坑槽编号': string
  'pothole_id'?: number | null
  '请求袋数': number
  '领取袋数': number
  '结果': string
  '原因': string
  '回执号': string
  '作业轮次'?: string
}

export type DispatchReceipt = {
  '回执号': string
  '批次号': string
  '班次': string
  '班组': string
  '坑槽编号': string
  'pothole_id'?: number | null
  '作业轮次': string
  '领取袋数': number
  '方案编号'?: string
  '状态': string
  '时间': string
}

export type DispatchBatch = {
  id: number
  '批次号': string
  '班次': string
  '方案编号': string
  '本车袋数': number
  '实领用量': number
  '尚余用料': number
  '明细': DispatchDetail[]
  '回执': DispatchReceipt[]
  '状态': string
  '创建时间': string
}

export type DispatchResult = {
  ok: boolean
  message: string
  replayed: boolean
  batch: DispatchBatch
  receipts: DispatchReceipt[]
  已派出: string[]
  未派出: { 坑槽编号: string; 原因: string }[]
  实领用量: number
  尚余用料: number
  entry: EntryRow | null
}

export type PlanReceipts = {
  '方案编号': string
  '派工清单': string
  receipts: DispatchReceipt[]
  '实领用量': number
  '尚余用料': number
  '未派出坑槽': {
    '坑槽编号': string
    'pothole_id'?: number | null
    '所需袋数': number
    '未派出原因': string
  }[]
  '派工批次': string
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
