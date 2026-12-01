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

// --- 跨模块联动 API ---

export async function loadCrossDashboard(): Promise<any> {
  const response = await request('/api/cross/dashboard')
  if (!response.ok) throw new Error('跨模块看板读取失败')
  return await response.json()
}

export async function loadRouteObservations(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/observations`)
  if (!response.ok) throw new Error('路线关联观测加载失败')
  return await response.json()
}

export async function loadRouteIllegalClues(routeId: number): Promise<any> {
  const response = await request(`/api/cross/route/${routeId}/illegal-clues`)
  if (!response.ok) throw new Error('路线关联线索加载失败')
  return await response.json()
}

export async function loadReportSummary(reportId: number): Promise<any> {
  const response = await request(`/api/cross/report/${reportId}/summary`)
  if (!response.ok) throw new Error('报告汇总加载失败')
  return await response.json()
}

// --- 样本查借/移库流转 API ---

const CIRC_BASE = '/api/sample-circulation'

async function readOrThrow(response: Response, fallback: string): Promise<any> {
  const body = await response.json().catch(() => ({}))
  if (!response.ok) throw new Error(body.detail ?? fallback)
  return body
}

export async function searchAvailableSamples(sampleNo = '', station = ''): Promise<any> {
  const query = new URLSearchParams()
  if (sampleNo) query.set('sample_no', sampleNo)
  if (station) query.set('station', station)
  const response = await request(`${CIRC_BASE}/available?${query.toString()}`)
  return readOrThrow(response, '可借阅样本检索失败')
}

export async function getSampleCirculationDetail(sampleId: number): Promise<any> {
  const response = await request(`${CIRC_BASE}/samples/${sampleId}`)
  return readOrThrow(response, '样本档案回查失败')
}

export async function listSampleLoans(station = '', status = ''): Promise<any> {
  const query = new URLSearchParams()
  if (station) query.set('station', station)
  if (status) query.set('status', status)
  const response = await request(`${CIRC_BASE}/loans?${query.toString()}`)
  return readOrThrow(response, '查借单加载失败')
}

export async function createSampleLoan(payload: {
  sample_id: number
  station: string
  applicant: string
  project_id: number
  remark?: string
}): Promise<any> {
  const response = await request(`${CIRC_BASE}/loans`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return readOrThrow(response, '查借单登记失败')
}

export async function acceptSampleLoan(
  loanId: number,
  station: string,
  custodian: string,
): Promise<any> {
  const response = await request(`${CIRC_BASE}/loans/${loanId}/accept`, {
    method: 'POST',
    body: JSON.stringify({ station, custodian }),
  })
  return readOrThrow(response, '查借单受理失败')
}

export async function issueSampleLoan(
  loanId: number,
  station: string,
  custodian: string,
): Promise<any> {
  const response = await request(`${CIRC_BASE}/loans/${loanId}/issue`, {
    method: 'POST',
    body: JSON.stringify({ station, custodian }),
  })
  return readOrThrow(response, '实物发放失败')
}

export async function listSampleTransfers(status = ''): Promise<any> {
  const query = new URLSearchParams()
  if (status) query.set('status', status)
  const response = await request(`${CIRC_BASE}/transfers?${query.toString()}`)
  return readOrThrow(response, '移库单加载失败')
}

export async function createSampleTransfer(payload: {
  sample_id: number
  from_station: string
  to_station: string
  custodian: string
  remark?: string
}): Promise<any> {
  const response = await request(`${CIRC_BASE}/transfers`, {
    method: 'POST',
    body: JSON.stringify(payload),
  })
  return readOrThrow(response, '移库单登记失败')
}

export async function acceptSampleTransfer(
  transferId: number,
  station: string,
  custodian: string,
): Promise<any> {
  const response = await request(`${CIRC_BASE}/transfers/${transferId}/accept`, {
    method: 'POST',
    body: JSON.stringify({ station, custodian }),
  })
  return readOrThrow(response, '移库单受理失败')
}

export async function receiveSampleTransfer(
  transferId: number,
  station: string,
  custodian: string,
): Promise<any> {
  const response = await request(`${CIRC_BASE}/transfers/${transferId}/receive`, {
    method: 'POST',
    body: JSON.stringify({ station, custodian }),
  })
  return readOrThrow(response, '移库签收失败')
}

export async function getResearchTrack(projectId: number): Promise<any> {
  const response = await request(`${CIRC_BASE}/research/${projectId}/track`)
  return readOrThrow(response, '跟踪进度回查失败')
}

export async function runResearchTrack(projectId: number): Promise<any> {
  const response = await request(`${CIRC_BASE}/research/${projectId}/track`, { method: 'POST' })
  return readOrThrow(response, '跟踪进度更新失败')
}
