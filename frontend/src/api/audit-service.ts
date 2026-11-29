import { request } from './client'

export type PackItem = {
  evidence_id: number
  evidence_no: string
  证据状态: string
  已撤回: boolean
  轮次编号: string
  抽样依据: string
  抽样说明: string
  报表ID: number
  报表名称: string
  报表统计周期: string
  版本ID: number | null
  版本号: string | null
  版本状态: string | null
  版本快照: Record<string, string> | null
  复算指标: Record<string, number | string> | null
  版本统计期间: string | null
  签认人: string | null
  签认时间: string | null
  回执编号: string | null
  核验结论: string | null
  可立即复算: boolean
  待确认更正: { version_id: number; version: string; 快照字段: Record<string, string> } | null
  复算待办状态: string | null
  备注说明: string | null
}

export type EvidencePack = {
  round: Record<string, string | number | boolean>
  exported_at: string
  summary: {
    证据总数: number
    已签认证据: number
    待签入证据: number
    已撤回证据: number
    可立即复算: number
    暂不可复算: { evidence_no: string; 报表名称: string; 原因: string }[]
  }
  items: PackItem[]
  pending_corrections: Record<string, unknown>[]
  recalc_todo: Record<string, unknown>[]
}

type ActionResponse = { ok: boolean; message: string; entry: Record<string, unknown> | null }

async function post(path: string, body: object = {}): Promise<ActionResponse> {
  const response = await request(path, { method: 'POST', body: JSON.stringify(body) })
  if (!response.ok) throw new Error(`接口返回 ${response.status}`)
  return await response.json()
}

export async function fetchEvidencePack(roundId = 1): Promise<EvidencePack> {
  const response = await request(`/api/audit/packs/${roundId}`)
  if (!response.ok) throw new Error('审计证据包读取失败')
  return await response.json()
}

export async function downloadEvidencePack(roundId = 1): Promise<void> {
  const response = await request(`/api/audit/packs/${roundId}/export`)
  if (!response.ok) throw new Error('审计证据包导出失败')
  const url = URL.createObjectURL(await response.blob())
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `audit_pack_round_${roundId}.csv`
  document.body.appendChild(anchor)
  anchor.click()
  document.body.removeChild(anchor)
  URL.revokeObjectURL(url)
}

export function signInEvidence(evidenceId: number, operator = '审计专员') {
  return post(`/api/audit/evidence/${evidenceId}/sign-in`, { operator })
}

export function withdrawEvidence(evidenceId: number, reason: string) {
  return post(`/api/audit/evidence/${evidenceId}/withdraw`, { reason })
}

export function recalcByReceipt(receiptNo: string, period?: string) {
  return post('/api/audit/recalc', { receipt_no: receiptNo, period: period || null })
}

export function createCorrection(
  reportId: number,
  changes: Record<string, string>,
  reason: string,
  metrics: Record<string, number> | null,
) {
  return post(`/api/audit/reports/${reportId}/corrections`, { changes, reason, metrics })
}

export function confirmCorrection(versionId: number) {
  return post(`/api/audit/versions/${versionId}/confirm-correction`)
}
