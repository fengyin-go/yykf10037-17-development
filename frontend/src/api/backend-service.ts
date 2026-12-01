import { request } from './client'
import { moduleMeta } from '@/data/modules'
import type { ActionResult, EntryRow, OverviewResult, PageResult } from '@/data/types'

export { moduleMeta }

export async function listEntries(
  key: string,
  filters: Record<string, string> = {},
): Promise<PageResult> {
  const query = new URLSearchParams(filters).toString()
  const response = await request(`/api/${key}?${query}`)
  if (!response.ok) throw new Error('业务数据读取失败')
  return await response.json()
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

// 跨模块协同接口

export interface EventImpactResult {
  灾害事件: string
  事件状态: string
  发生地点: string
  影响范围: string
  关联模块: Array<{
    module: string
    count: number
    entries: Array<{
      id: number
      模块: string
      标识: string
      状态: string
      待处理: boolean
      异常: boolean
    }>
  }>
  总关联记录数: number
}

export async function getEventImpact(eventId: number): Promise<EventImpactResult> {
  const response = await request(`/api/cross-module/event-impact/${eventId}`)
  if (!response.ok) throw new Error('灾害影响链查询失败')
  return await response.json()
}

export interface StockCheckResult {
  请求数量: number
  可用储量: number
  是否充足: boolean
  匹配站点: Array<{
    站点名称: string
    现存数量: number
  }>
  短缺数量: number
}

export async function checkStock(material: string, quantity: number): Promise<StockCheckResult> {
  const response = await request(`/api/cross-module/stock-check?material_name=${encodeURIComponent(material)}&quantity=${quantity}`)
  if (!response.ok) throw new Error('储量查询失败')
  return await response.json()
}

// 避难场所办理接口：准备依据联、收人、关场资格与班次办理页。

export type PreparationSlip = {
  id: number
  依据联编号: string
  warning_id: number
  预警编号: string
  预警类型: string
  片区: string
  来源: string
  依据说明: string
  接收资格: string
  状态: string
  登记人: string
  班次: string
  当前有效: boolean
  安排家庭: Array<{
    家庭: string
    人数: number
    状态: string
    进门时间: string
    依据联编号: string
    预警编号: string
  }>
}

export type ShelterEligibility = {
  场所编号: number
  场所名称: string
  场所状态: string
  有效预警编号: string[]
  生效依据联: string[]
  未结束接纳: string[]
  可接纳: boolean
  可结束准备: boolean
  可关闭: boolean
  不满足原因: {
    接纳: string[]
    结束准备: string[]
    关闭: string[]
  }
}

export type ShelterHandlingView = {
  班次: { id: number; 班次: string; 状态: string; 值班员: string }
  场所: { id: number; 场所名称: string; 所在区域: string; 场所状态: string }
  数据来源: string
  场所状态: string
  纳入预警编号: string[]
  实时状态: string
  实时纳入预警编号: string[]
  上个班状态: string | null
  上个班纳入预警编号: string[] | null
  上个班已安排家庭: string[] | null
  与上个班一致: boolean | null
  对账纳入预警编号: string[]
  准备依据联: PreparationSlip[]
  已安排家庭: Array<{ id: number; 家庭: string; 人数: number; 状态: string; 进门时间: string; 依据联编号: string; 预警编号: string }>
  资格: ShelterEligibility
}

export type ActionMessage = { ok: boolean; message: string }

export async function listShifts(): Promise<Array<{ id: number; 班次: string; 状态: string; 值班员: string }>> {
  const response = await request('/api/shelter-handling/shifts')
  if (!response.ok) throw new Error('班次读取失败')
  const payload = await response.json()
  return payload.items
}

export async function getShelterHandling(
  shelterId: number,
  shiftId?: number,
): Promise<ShelterHandlingView> {
  const query = shiftId === undefined ? '' : `?shift_id=${shiftId}`
  const response = await request(`/api/shelter-handling/shelters/${shelterId}/view${query}`)
  if (!response.ok) throw new Error('场所办理页读取失败')
  return await response.json()
}

export async function registerBasis(
  shelterId: number,
  body: { warning_id?: number; warning_no?: string; basis?: string; operator?: string; shift_id?: number },
): Promise<{ ok: boolean; message: string }> {
  const response = await request(`/api/shelter-handling/shelters/${shelterId}/basis`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return await response.json()
}

export async function registerAdmission(
  shelterId: number,
  body: { family: string; people: number; slip_no?: string; warning_id?: number },
): Promise<{ ok: boolean; message: string }> {
  const response = await request(`/api/shelter-handling/shelters/${shelterId}/admissions`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
  return await response.json()
}

export async function closeCheck(shelterIds: number[]): Promise<{
  全部可关闭: boolean
  items: ShelterEligibility[]
}> {
  const response = await request('/api/shelter-handling/close-check', {
    method: 'POST',
    body: JSON.stringify({ shelter_ids: shelterIds }),
  })
  if (!response.ok) throw new Error('关场资格核对失败')
  return await response.json()
}

export async function listWarningFacts(shelterId: number): Promise<Array<Record<string, unknown>>> {
  const response = await request(`/api/shelter-handling/warning-facts?shelter_id=${shelterId}`)
  if (!response.ok) throw new Error('预警事实读取失败')
  const payload = await response.json()
  return payload.items
}