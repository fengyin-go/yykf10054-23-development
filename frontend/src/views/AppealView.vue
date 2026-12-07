<template>
  <section class="page" data-module="appeal">
    <header class="page-head">
      <div>
        <h2>标注申诉 · 试诊凭据复核台</h2>
        <p class="page-desc">
          集中处理训练标注争议：每笔申诉对应一张独立的候选模型暂停试诊凭据；复核办结后执行恢复资格，只解除本笔争议造成的暂停。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn primary" to="/training" data-testid="goto-training">去训练样本发起申诉</RouterLink>
        <button class="btn" data-testid="refresh-appeal" type="button" @click="reloadAll">刷新</button>
      </div>
    </header>

    <div class="stat-row">
      <article class="stat-card"><span class="stat-label">申诉总数</span><strong class="stat-value">{{ appeals.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">待复核 / 复核中</span><strong class="stat-value">{{ pendingAppeals.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">待恢复（已复核）</span><strong class="stat-value">{{ reviewableAppeals.length }}</strong></article>
      <article class="stat-card"><span class="stat-label">暂停中凭据</span><strong class="stat-value" :class="{ 'danger-value': activeCredentials.length > 0 }">{{ activeCredentials.length }}</strong></article>
    </div>

    <p v-if="notice" class="notice-bar" role="status" data-testid="appeal-console-notice">{{ notice }}</p>
    <p v-if="errorMessage" class="error-text" data-testid="appeal-console-error">{{ errorMessage }}</p>

    <nav class="tabs" aria-label="申诉流转分区">
      <button class="tab-btn" :class="{ active: tab === 'appeals' }" data-testid="tab-appeals" type="button" @click="tab = 'appeals'">
        标注申诉（{{ appeals.length }}）
      </button>
      <button class="tab-btn" :class="{ active: tab === 'credentials' }" data-testid="tab-credentials" type="button" @click="tab = 'credentials'">
        暂停试诊凭据（{{ credentials.length }}）
      </button>
      <button class="tab-btn" :class="{ active: tab === 'trials' }" data-testid="tab-trials" type="button" @click="tab = 'trials'">
        试诊结果（{{ trials.length }}）
      </button>
    </nav>

    <!-- 申诉列表 -->
    <div v-if="tab === 'appeals'">
      <article
        v-for="a in appeals"
        :key="String(a.id)"
        class="appeal-card"
        :class="{ 'is-active': a.status === '待复核' || a.status === '复核中' }"
        :data-testid="`console-appeal-${a.id}`"
      >
        <div class="appeal-card-head">
          <span class="appeal-no">{{ a['申诉编号'] }}</span>
          <span class="badge" :class="`badge-${a.status}`" data-testid="console-appeal-status">{{ a.status }}</span>
          <span class="badge" :class="`badge-${credentialStatus(a)}`">{{ a['关联凭据'] }} · {{ credentialStatus(a) }}</span>
          <span v-if="a['复核结论']" class="badge" :class="a['复核结论'] === '支持' ? 'badge-已成立' : 'badge-已驳回'">复核：{{ a['复核结论'] }}</span>
          <RouterLink class="link" :to="`/training`" :data-testid="`console-sample-${a.id}`">样本 {{ a['样本编号'] }}</RouterLink>
        </div>
        <div class="appeal-meta">
          <span>争议标签：<b>{{ a['争议标签'] }}</b></span>
          <span>候选模型：{{ a['候选模型'] }}</span>
          <span>申诉人：{{ a['申诉人'] }}</span>
          <span v-if="a['复核人']">复核人：{{ a['复核人'] }}</span>
          <span v-if="a['关联试诊']">试诊：{{ a['关联试诊'] }}</span>
          <span>提交：{{ a['提交时间'] }}</span>
        </div>
        <span class="snapshot-label">样本原文（保留）</span>
        <div class="quote-block">{{ a['样本原文'] }}</div>
        <span class="snapshot-label">证据说明</span>
        <div class="quote-block">{{ a['证据说明'] }}</div>
        <div class="appeal-actions">
          <button v-if="a.status === '待复核'" class="btn" type="button" :data-testid="`console-start-${a.id}`" @click="beginReview(a)">开始复核</button>
          <template v-if="a.status === '待复核' || a.status === '复核中'">
            <button class="btn" type="button" :data-testid="`console-reject-${a.id}`" @click="openReview(a, '驳回')">复核驳回</button>
            <button class="btn primary" type="button" :data-testid="`console-uphold-${a.id}`" @click="openReview(a, '支持')">复核支持</button>
          </template>
          <button
            v-if="a.status === '已驳回' || a.status === '已成立'"
            class="btn primary"
            type="button"
            :data-testid="`console-restore-${a.id}`"
            @click="restoreOne(a)"
          >恢复资格（仅解除本笔暂停）</button>
          <button v-if="a['关联试诊']" class="btn ghost" type="button" :data-testid="`console-trace-${a.id}`" @click="showTrace(a)">
            从试诊结果定位申诉
          </button>
          <span v-if="a.status === '已恢复'" class="muted-note">已于 {{ a['恢复时间'] }} 恢复</span>
        </div>
      </article>
      <p v-if="!appeals.length" class="empty-state">暂无申诉记录</p>
    </div>

    <!-- 凭据列表 -->
    <div v-else-if="tab === 'credentials'" class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>凭据编号</th><th>候选模型</th><th>样本</th><th>争议标签</th><th>申诉</th>
            <th>状态</th><th>暂停原因 / 解除信息</th><th>创建 / 解除时间</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="c in credentials" :key="String(c.id)" :data-testid="`credential-row-${c.id}`">
            <td>{{ c['凭据编号'] }}</td>
            <td>{{ c['候选模型'] }}<br /><span class="muted-text">{{ c['模型编号'] }}</span></td>
            <td>{{ c['样本编号'] }}</td>
            <td>{{ c['争议标签'] }}</td>
            <td>{{ c['申诉编号'] }}</td>
            <td><span class="badge" :class="`badge-${c.status}`">{{ c.status }}</span></td>
            <td>
              <div>{{ c['暂停原因'] }}</div>
              <div v-if="c['解除时间']" class="muted-note">解除：{{ c['解除动作'] }} · {{ c['解除时间'] }} {{ c['解除备注'] }}</div>
            </td>
            <td>{{ c['创建时间'] }}<br /><span class="muted-text">{{ c['解除时间'] || '—' }}</span></td>
          </tr>
          <tr v-if="!credentials.length"><td colspan="8" class="empty-state">暂无试诊凭据</td></tr>
        </tbody>
      </table>
    </div>

    <!-- 试诊结果列表 -->
    <div v-else class="table-scroll">
      <table class="data-table">
        <thead>
          <tr>
            <th>试诊编号</th><th>候选模型</th><th>样本 / 标签</th><th>诊断结果</th><th>状态</th>
            <th>申诉定位</th><th>发起人 / 时间</th><th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="t in trials" :key="String(t.id)" :data-testid="`trial-row-${t.id}`">
            <td>{{ t['试诊编号'] }}</td>
            <td>{{ t['候选模型'] }}</td>
            <td>{{ t['样本编号'] }}<br /><span class="muted-text">标签：{{ t['试诊标签'] }}</span></td>
            <td>{{ t['诊断结果'] }}（{{ t['置信度'] }}）</td>
            <td><span class="badge" :class="`badge-${t['试诊状态'] || t.status}`">{{ t['试诊状态'] }}</span></td>
            <td>
              <span v-if="t['申诉编号']" class="badge badge-复核中">{{ t['申诉编号'] }}</span>
              <span v-else class="muted-text">—</span>
            </td>
            <td>{{ t['发起人'] }}<br /><span class="muted-text">{{ t['创建时间'] }}</span></td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`trial-trace-${t.id}`" @click="showTraceForTrial(t)">查看详情并定位申诉</button>
            </td>
          </tr>
          <tr v-if="!trials.length"><td colspan="8" class="empty-state">暂无试诊记录</td></tr>
        </tbody>
      </table>
    </div>

    <!-- 复核弹窗 -->
    <div v-if="reviewModal.open" class="modal-backdrop" data-testid="console-review-modal">
      <form class="modal narrow" @submit.prevent="submitReview">
        <h3>复核申诉 {{ reviewModal.appeal?.['申诉编号'] }}</h3>
        <p class="muted-note">结论：<b>{{ reviewModal.decision }}</b>；复核后还需在申诉卡片上执行「恢复资格」解除对应凭据。</p>
        <label class="form-row"><span>复核人</span><input v-model="reviewModal.reviewer" data-testid="console-reviewer" /></label>
        <label class="form-row"><span>复核意见</span><textarea v-model="reviewModal.opinion" data-testid="console-opinion"></textarea></label>
        <p v-if="reviewModal.error" class="error-text">{{ reviewModal.error }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="reviewModal.open = false">取消</button>
          <button class="btn primary" data-testid="console-submit-review" type="submit" :disabled="reviewModal.submitting">
            {{ reviewModal.submitting ? '提交中…' : `确认${reviewModal.decision}` }}
          </button>
        </div>
      </form>
    </div>

    <!-- 结果详情 + 申诉定位 -->
    <div v-if="traceModal.open" class="modal-backdrop" data-testid="console-trace-modal" @click.self="traceModal.open = false">
      <div class="modal wide">
        <div class="panel-head">
          <h3>试诊结果详情 · {{ traceModal.trace?.trial?.['试诊编号'] }}</h3>
          <button class="btn ghost" type="button" @click="traceModal.open = false">关闭</button>
        </div>
        <div v-if="traceModal.loading" class="muted-note">读取中…</div>
        <template v-else-if="traceModal.trace">
          <div class="snapshot-grid">
            <div><span class="snapshot-label">候选模型</span><strong>{{ traceModal.trace.trial['候选模型'] }}</strong></div>
            <div><span class="snapshot-label">试诊标签</span><strong>{{ traceModal.trace.trial['试诊标签'] }}</strong></div>
            <div><span class="snapshot-label">诊断结果</span><strong>{{ traceModal.trace.trial['诊断结果'] }}（{{ traceModal.trace.trial['置信度'] }}）</strong></div>
          </div>
          <span class="snapshot-label">结果详情 JSON</span>
          <pre class="trace-box" data-testid="console-trace-detail">{{ traceDetailText }}</pre>
          <div v-if="traceModal.trace.appeal" class="appeal-card" data-testid="console-trace-appeal">
            <div class="appeal-card-head">
              <span class="appeal-no">{{ traceModal.trace.appeal['申诉编号'] }}</span>
              <span class="badge" :class="`badge-${traceModal.trace.appeal.status}`">{{ traceModal.trace.appeal.status }}</span>
              <span class="badge" :class="`badge-${traceModal.trace.credential?.status || ''}`">
                {{ traceModal.trace.credential?.['凭据编号'] }} · {{ traceModal.trace.credential?.status }}
              </span>
            </div>
            <div class="quote-block">{{ traceModal.trace.appeal['证据说明'] }}</div>
          </div>
          <p v-else class="muted-note">该试诊结果尚未关联申诉。</p>
        </template>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { listEntries } from '@/api/backend-service'
import {
  getTrialAppealTrace,
  restoreAppeal,
  reviewAppeal,
  startReviewAppeal,
  type AppealRow,
  type AppealTrace,
  type CredentialRow,
  type TrialRow,
} from '@/api/dispute'

type TabKey = 'appeals' | 'credentials' | 'trials'
const tab = ref<TabKey>('appeals')
const appeals = ref<AppealRow[]>([])
const credentials = ref<CredentialRow[]>([])
const trials = ref<TrialRow[]>([])
const errorMessage = ref('')
const notice = ref('')

const pendingAppeals = computed(() => appeals.value.filter((a) => a.status === '待复核' || a.status === '复核中'))
const reviewableAppeals = computed(() => appeals.value.filter((a) => a.status === '已驳回' || a.status === '已成立'))
const activeCredentials = computed(() => credentials.value.filter((c) => c.status === '暂停中'))

function credentialStatus(a: AppealRow): string {
  return credentials.value.find((c) => c['申诉编号'] === a['申诉编号'])?.status || (a.status === '已恢复' ? '已解除' : '暂停中')
}

function flashNotice(message: string) {
  notice.value = message
  window.setTimeout(() => {
    if (notice.value === message) notice.value = ''
  }, 6000)
}

async function reloadAll() {
  errorMessage.value = ''
  try {
    const [a, c, t] = await Promise.all([
      listEntries('appeal'),
      listEntries('credential'),
      listEntries('trial'),
    ])
    appeals.value = a.items as unknown as AppealRow[]
    credentials.value = c.items as unknown as CredentialRow[]
    trials.value = t.items as unknown as TrialRow[]
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '申诉台数据读取失败'
  }
}

async function beginReview(a: AppealRow) {
  try {
    const result = await startReviewAppeal(a.id, { reviewer: a['复核人'] || '复核负责人' })
    if (!result.ok) throw new Error(result.message)
    flashNotice(result.message)
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '受理复核失败'
  }
}

const reviewModal = ref<{
  open: boolean
  appeal: AppealRow | null
  decision: '驳回' | '支持'
  reviewer: string
  opinion: string
  submitting: boolean
  error: string
}>({ open: false, appeal: null, decision: '驳回', reviewer: '沈砚（复核负责人）', opinion: '', submitting: false, error: '' })

function openReview(a: AppealRow, decision: '驳回' | '支持') {
  reviewModal.value = {
    open: true,
    appeal: a,
    decision,
    reviewer: a['复核人'] || '沈砚（复核负责人）',
    opinion: a['复核意见'] || '',
    submitting: false,
    error: '',
  }
}

async function submitReview() {
  const modal = reviewModal.value
  if (!modal.appeal) return
  modal.submitting = true
  modal.error = ''
  try {
    const result = await reviewAppeal(modal.appeal.id, {
      decision: modal.decision,
      reviewer: modal.reviewer.trim(),
      opinion: modal.opinion.trim(),
    })
    if (!result.ok) throw new Error(result.message)
    modal.open = false
    flashNotice(result.message)
    await reloadAll()
  } catch (error) {
    modal.error = error instanceof Error ? error.message : '复核提交失败'
  } finally {
    modal.submitting = false
  }
}

async function restoreOne(a: AppealRow) {
  try {
    const result = await restoreAppeal(a.id)
    if (!result.ok) throw new Error(result.message)
    flashNotice(result.message)
    await reloadAll()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '恢复资格失败'
  }
}

const traceModal = ref<{ open: boolean; loading: boolean; trace: AppealTrace | null }>({
  open: false,
  loading: false,
  trace: null,
})
const traceDetailText = computed(() => (traceModal.value.trace ? JSON.stringify(traceModal.value.trace.detail, null, 2) : ''))

async function showTrace(a: AppealRow) {
  const trialId = a['试诊ID'] ?? trials.value.find((t) => t['试诊编号'] === a['关联试诊'])?.id
  if (trialId === null || trialId === undefined) {
    errorMessage.value = '该申诉未关联可定位的试诊结果'
    return
  }
  await loadTrace(Number(trialId))
}

async function showTraceForTrial(t: TrialRow) {
  await loadTrace(Number(t.id))
}

async function loadTrace(trialId: number) {
  traceModal.value = { open: true, loading: true, trace: null }
  try {
    traceModal.value.trace = await getTrialAppealTrace(trialId)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '试诊详情读取失败'
  } finally {
    traceModal.value.loading = false
  }
}

onMounted(reloadAll)
</script>

<style scoped>
.notice-bar {
  background: #e7f6ec;
  border: 1px solid #a9d8bb;
  color: #166534;
  border-radius: 8px;
  padding: 8px 12px;
  font-size: 13px;
  margin: 0 0 12px;
}
.error-text { display: block; margin: 8px 0; }
.muted-text { color: #94a3b8; font-size: 12px; }
.danger-value { color: #b42318; }
.snapshot-grid {
  display: grid;
  grid-template-columns: 1fr 1fr 1fr;
  gap: 10px 18px;
  margin-bottom: 4px;
}
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 10px; }
.panel-head h3 { margin: 0; }
@media (max-width: 720px) { .snapshot-grid { grid-template-columns: 1fr; } }
</style>
