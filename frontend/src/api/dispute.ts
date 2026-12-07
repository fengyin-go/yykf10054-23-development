/** 标注申诉 → 暂停试诊凭据 → 候选试诊 的专用接口封装。 */
import { request } from './client'
import type { ActionResult, EntryRow } from '@/data/types'

export type AppealRow = EntryRow & {
  申诉编号: string
  样本编号: string
  样本ID: number
  争议标签: string
  样本原文: string
  候选模型: string
  模型编号?: string
  模型ID: number
  申诉人: string
  证据说明: string
  复核人?: string
  复核结论?: string
  复核意见?: string
  关联凭据: string
  凭据ID?: number
  关联试诊?: string
  试诊ID?: number | null
  提交时间?: string
  复核时间?: string
  恢复时间?: string
  status: string
}

export type CredentialRow = EntryRow & {
  凭据编号: string
  模型ID: number
  模型编号?: string
  候选模型: string
  样本ID: number
  样本编号: string
  争议标签: string
  样本原文: string
  申诉ID: number
  申诉编号: string
  暂停原因: string
  创建时间?: string
  解除时间?: string
  解除动作?: string
  status: string
}

export type TrialRow = EntryRow & {
  试诊编号: string
  模型ID: number
  候选模型: string
  样本ID: number
  样本编号: string
  试诊标签: string
  样本原文: string
  诊断结果: string
  置信度: string
  试诊状态: string
  发起人: string
  申诉编号?: string
  凭据编号?: string
  结果详情: string
}

export type Eligibility = {
  found: boolean
  eligible: boolean
  model_id: number
  模型编号?: string
  模型版本?: string
  模型角色?: string
  接单状态?: string
  active_credentials: Array<{
    凭据编号: string
    申诉编号: string
    争议标签: string
    暂停原因: string
    创建时间?: string
  }>
  pending_appeals: Array<{
    申诉编号: string
    凭据编号: string
    争议标签: string
    申诉人: string
    申诉状态: string
  }>
  reasons: string[]
  message: string
}

export type AppealTrace = {
  trial: TrialRow
  detail: Record<string, unknown>
  appeal: AppealRow | null
  credential: CredentialRow | null
}

export type SampleAppeals = {
  sample: EntryRow
  items: AppealRow[]
  total: number
  credentials: CredentialRow[]
}

async function jsonOrThrow<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  if (!response.ok) {
    let detail = `接口返回 ${response.status}`
    try {
      const body = await response.json() as { detail?: string; message?: string }
      detail = body.detail || body.message || detail
    } catch {
      /* ignore */
    }
    throw new Error(detail)
  }
  return (await response.json()) as T
}

function postJson(path: string, body: Record<string, unknown>): Promise<ActionResult> {
  return jsonOrThrow<ActionResult>(path, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function listSampleAppeals(sampleId: number): Promise<SampleAppeals> {
  return jsonOrThrow<SampleAppeals>(`/api/training/${sampleId}/appeals`)
}

export function fileSampleAppeal(
  sampleId: number,
  body: {
    candidate_model_id: number
    evidence: string
    engineer?: string
    trial_id?: number | null
    reviewer?: string
    remark?: string
  },
): Promise<ActionResult> {
  return postJson(`/api/training/${sampleId}/appeals`, body as Record<string, unknown>)
}

export function reviewAppeal(
  appealId: number,
  body: { decision: '驳回' | '支持'; reviewer?: string; opinion?: string; remark?: string },
): Promise<ActionResult> {
  return postJson(`/api/appeal/${appealId}/review`, body as Record<string, unknown>)
}

export function startReviewAppeal(
  appealId: number,
  body: { reviewer?: string; opinion?: string } = {},
): Promise<ActionResult> {
  return postJson(`/api/appeal/${appealId}/actions`, {
    action: '开始复核',
    values: body,
  })
}

export function restoreAppeal(appealId: number, remark?: string): Promise<ActionResult> {
  return postJson(`/api/appeal/${appealId}/restore`, { remark })
}

export function getModelEligibility(modelId: number): Promise<Eligibility> {
  return jsonOrThrow<Eligibility>(`/api/model/${modelId}/eligibility`)
}

export function startModelTrial(
  modelId: number,
  body: {
    training_sample_id: number
    label?: string
    engineer?: string
    remark?: string
  },
): Promise<ActionResult> {
  return postJson(`/api/model/${modelId}/trials`, body as Record<string, unknown>)
}

export function getTrialAppealTrace(trialId: number): Promise<AppealTrace> {
  return jsonOrThrow<AppealTrace>(`/api/trial/${trialId}/appeal`)
}
