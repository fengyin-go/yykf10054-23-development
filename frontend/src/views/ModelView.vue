<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" data-testid="open-appeal-console" to="/appeal">申诉与凭据台</RouterLink>
        <button class="btn" data-testid="refresh-eligibility" type="button" @click="loadEligibility">刷新试诊资格</button>
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">登记{{ meta.entity }}</button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">导出{{ meta.name }}清单</button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">暂停接单候选</span>
        <strong class="stat-value" :class="{ 'danger-value': suspendedCount > 0 }">{{ suspendedCount }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">{{ item.status }}：{{ item.count }}</span>
    </p>

    <p v-if="notice" class="notice-bar" role="status" data-testid="model-notice">{{ notice }}</p>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>试诊资格（暂停凭据）</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td>
            <span
              v-if="eligOf(row)"
              class="eligibility-pill"
              :class="eligOf(row)!.eligible ? 'ok' : 'blocked'"
              :data-testid="`eligibility-${row.id}`"
              :title="eligOf(row)!.message"
            >
              {{ eligOf(row)!.eligible ? '可试诊' : (row['模型角色'] === '值班模型' ? '值班模型' : '暂停中') }}
            </span>
            <span v-else class="muted-text">读取中…</span>
          </td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runGenericAction(action, row)"
            >{{ action }}</button>
            <span class="action-divider" aria-hidden="true">|</span>
            <button
              class="link flow-link"
              type="button"
              :data-testid="`model-trial-${row.id}`"
              @click="openTrialDialog(row)"
            >发起试诊</button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 3" class="empty-state">暂无{{ meta.name }}数据</td>
        </tr>
      </tbody>
    </table></div>

    <!-- 登记模型弹窗 -->
    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 发起试诊弹窗：先用候选模型的暂停试诊凭据检查资格 -->
    <div v-if="trialForm.open" class="modal-backdrop" data-testid="trial-modal">
      <form class="modal" @submit.prevent="submitTrial">
        <h3>候选模型试诊 · {{ trialForm.model?.['模型版本'] }}</h3>
        <p class="muted-note">
          系统将使用该候选模型的<b>暂停试诊凭据</b>检查试诊资格；存在待办申诉时禁止新发起试诊。值班模型不参与候选试诊。
        </p>

        <div
          v-if="trialEligibility"
          class="eligibility-banner"
          :class="trialEligibility.eligible ? 'ok' : 'blocked'"
          data-testid="trial-eligibility-banner"
        >
          <strong>{{ trialEligibility.eligible ? '试诊资格正常' : '试诊资格未通过' }}</strong>
          <span>{{ trialEligibility.message }}</span>
          <ul v-if="trialEligibility.active_credentials.length" class="cred-list">
            <li v-for="c in trialEligibility.active_credentials" :key="c['凭据编号']">
              {{ c['凭据编号'] }} · 申诉 {{ c['申诉编号'] }} · 争议标签「{{ c['争议标签'] }}」
            </li>
          </ul>
        </div>

        <label class="form-row">
          <span>训练样本（试诊使用其标注与样本原文）</span>
          <select v-model="trialForm.sampleId" data-testid="trial-sample" required @change="onSampleChange">
            <option value="" disabled>请选择训练样本</option>
            <option v-for="s in samples" :key="String(s.id)" :value="Number(s.id)">
              {{ s['样本编号'] }} · {{ s['标注类型'] }} · {{ String(s['故障现象']).slice(0, 24) }}…
            </option>
          </select>
        </label>
        <label class="form-row">
          <span>试诊标签（默认取样本已提交标注，例如「轴承标注」）</span>
          <input v-model="trialForm.label" data-testid="trial-label" placeholder="例如：轴承标注" />
        </label>
        <label class="form-row">
          <span>发起人</span>
          <input v-model="trialForm.engineer" data-testid="trial-engineer" placeholder="例如：周屿（算法员）" />
        </label>
        <p v-if="trialForm.error" class="error-text" data-testid="trial-error">{{ trialForm.error }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="trialForm.open = false">取消</button>
          <button
            class="btn primary"
            data-testid="submit-trial"
            type="submit"
            :disabled="trialForm.submitting || (trialEligibility !== null && !trialEligibility.eligible)"
          >
            {{ trialForm.submitting ? '试诊中…' : '发起试诊并生成结果' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text" data-testid="page-error">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import {
  getModelEligibility,
  startModelTrial,
  type Eligibility,
} from '@/api/dispute'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('model')
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const notice = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const samples = ref<EntryRow[]>([])
const eligMap = ref<Record<number, Eligibility>>({})

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  { label: meta.metrics[2], value: rows.value.filter((row) => row.status === '已确认').length },
])
const suspendedCount = computed(
  () => rows.value.filter((row) => row['模型角色'] === '候选模型' && row['接单状态'] === '暂停接单').length,
)
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({ status, count: rows.value.filter((row) => String(row.status) === status).length })),
)

function eligOf(row: EntryRow): Eligibility | undefined {
  return eligMap.value[Number(row.id)]
}

function resetFilters() {
  filters.value = {}
  void reload()
}

function flashNotice(message: string) {
  notice.value = message
  window.setTimeout(() => {
    if (notice.value === message) notice.value = ''
  }, 6000)
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function runGenericAction(action: string, row: EntryRow) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action)
    if (!result.ok) throw new Error(result.message)
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
    await loadEligibility()
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

async function loadSamples() {
  try {
    const page = await listEntries('training')
    samples.value = page.items
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '训练样本读取失败'
  }
}

async function loadEligibility() {
  const entries = rows.value
  const results = await Promise.all(
    entries.map(async (row) => {
      try {
        return [Number(row.id), await getModelEligibility(Number(row.id))] as const
      } catch {
        return null
      }
    }),
  )
  const map: Record<number, Eligibility> = {}
  for (const item of results) {
    if (item) map[item[0]] = item[1]
  }
  eligMap.value = map
}

// ---- 发起试诊 ----
const trialForm = ref<{
  open: boolean
  model: EntryRow | null
  sampleId: number | ''
  label: string
  engineer: string
  submitting: boolean
  error: string
}>({ open: false, model: null, sampleId: '', label: '', engineer: '算法员', submitting: false, error: '' })
const trialEligibility = ref<Eligibility | null>(null)

async function openTrialDialog(row: EntryRow) {
  trialForm.value = {
    open: true,
    model: row,
    sampleId: '',
    label: String(row['试诊标签'] ?? ''),
    engineer: '算法员',
    submitting: false,
    error: '',
  }
  trialEligibility.value = null
  try {
    trialEligibility.value = await getModelEligibility(Number(row.id))
  } catch (error) {
    trialForm.value.error = error instanceof Error ? error.message : '试诊资格读取失败'
  }
  if (!samples.value.length) await loadSamples()
}

function onSampleChange() {
  const sample = samples.value.find((s) => Number(s.id) === Number(trialForm.value.sampleId))
  if (sample && !trialForm.value.label) {
    trialForm.value.label = String(sample['标注类型'] ?? '')
  }
}

async function submitTrial() {
  const form = trialForm.value
  form.error = ''
  if (!form.model) return
  if (form.sampleId === '') {
    form.error = '请选择训练样本'
    return
  }
  if (!form.label.trim()) {
    form.error = '请填写试诊标签（如：轴承标注）'
    return
  }
  form.submitting = true
  try {
    const result = await startModelTrial(Number(form.model.id), {
      training_sample_id: Number(form.sampleId),
      label: form.label.trim(),
      engineer: form.engineer.trim() || '算法员',
    })
    if (!result.ok) throw new Error(result.message)
    form.open = false
    flashNotice(result.message)
    await Promise.all([reload(), loadSamples()])
  } catch (error) {
    form.error = error instanceof Error ? error.message : '发起试诊失败'
  } finally {
    form.submitting = false
  }
}

onMounted(async () => {
  await Promise.all([reload(), loadSamples()])
})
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
.muted-text { color: #94a3b8; }
.action-divider { color: #cbd5e1; margin: 0 2px; }
.danger-value { color: #b42318; }
.eligibility-banner { border-radius: 8px; padding: 10px 12px; margin-bottom: 14px; font-size: 13px; display: flex; flex-direction: column; gap: 4px; }
.eligibility-banner.ok { background: #e7f6ec; border: 1px solid #a9d8bb; color: #166534; }
.eligibility-banner.blocked { background: #fdecec; border: 1px solid #f3b8b2; color: #b42318; }
.cred-list { margin: 4px 0 0; padding-left: 18px; }
.cred-list li { margin: 2px 0; }
</style>
