<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" data-testid="open-appeal-console" to="/appeal">标注申诉复核台</RouterLink>
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
      <span class="legend-item">样本资格「争议中」：{{ disputedCount }}</span>
    </p>

    <p v-if="notice" class="notice-bar" role="status" data-testid="flow-notice">{{ notice }}</p>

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
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column" :class="{ 'cell-clamp': longFields.includes(column) }" :title="String(row[column] ?? '')">
            <span v-if="column === '样本资格'">{{ row[column] ?? '正常' }}</span>
            <span v-else-if="column === '争议标签' && !row[column]" class="muted-text">—</span>
            <span v-else>{{ row[column] ?? '—' }}</span>
          </td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runGenericAction(action, row)"
            >
              {{ action }}
            </button>
            <span class="action-divider" aria-hidden="true">|</span>
            <button
              class="link flow-link"
              type="button"
              :data-testid="`training-appeal-${row.id}`"
              @click="openAppealDialog(row)"
            >
              发起申诉
            </button>
            <button
              class="link"
              type="button"
              :data-testid="`training-appeals-${row.id}`"
              @click="openPanel(row)"
            >
              申诉记录<template v-if="appealCountOf(row) > 0">（{{ appealCountOf(row) }}）</template>
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <!-- 登记样本弹窗（与通用工作台一致） -->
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

    <!-- 发起申诉弹窗：为算法员新增的标注申诉流转入口 -->
    <div v-if="appealForm.open" class="modal-backdrop" data-testid="appeal-modal">
      <form class="modal wide" @submit.prevent="submitAppeal">
        <h3>为标注发起申诉 · 流转样本资格</h3>
        <p class="muted-note">
          申诉将把已申请复核的训练标签关联到<b>候选模型</b>的暂停试诊凭据；争议标签与样本原文永久保留，申诉不会改变值班模型。
        </p>

        <div class="snapshot-grid">
          <div>
            <span class="snapshot-label">样本编号</span>
            <strong>{{ appealForm.sample?.['样本编号'] }}</strong>
          </div>
          <div>
            <span class="snapshot-label">争议标签（提交的标注，保留不改写）</span>
            <span class="badge badge-待复核" data-testid="appeal-disputed-label">{{ appealForm.sample?.['标注类型'] }}</span>
          </div>
        </div>
        <span class="snapshot-label">样本原文（保留）</span>
        <div class="quote-block" data-testid="appeal-original-text">{{ appealForm.sample?.['故障现象'] }}</div>

        <div class="form-grid">
          <label class="form-row">
            <span>关联候选模型（仅候选模型可被暂停试诊）</span>
            <select v-model="appealForm.candidateId" data-testid="appeal-candidate" required>
              <option value="" disabled>请选择候选模型</option>
              <option v-for="m in candidateModels" :key="String(m.id)" :value="Number(m.id)">
                {{ m['模型编号'] || m.id }} · {{ m['模型版本'] }}（{{ m['模型角色'] || '候选模型' }} / {{ m['接单状态'] || '可接单' }}）
              </option>
              <option v-for="m in dutyModels" :key="`duty-${String(m.id)}`" :value="Number(m.id)" disabled>
                {{ m['模型编号'] || m.id }} · {{ m['模型版本'] }}（值班模型，不可申诉）
              </option>
            </select>
          </label>
          <label class="form-row">
            <span>申诉人（算法员 / 工程师）</span>
            <input v-model="appealForm.engineer" data-testid="appeal-engineer" placeholder="例如：周屿（算法员）" />
          </label>
        </div>

        <label class="form-row">
          <span>关联的实际试诊结果（可选，用于从模型结果详情定位本申诉）</span>
          <select v-model="appealForm.trialId" data-testid="appeal-trial">
            <option value="">不关联试诊结果（系统将自动关联同场景最新试诊）</option>
            <option v-for="t in trialOptions" :key="String(t.id)" :value="Number(t.id)">
              {{ t['试诊编号'] }} · {{ t['候选模型'] }} · 标签「{{ t['试诊标签'] }}」→ {{ t['诊断结果'] }}
            </option>
          </select>
        </label>

        <label class="form-row">
          <span>证据说明（两名工程师的相反证据请分别发起独立申诉）</span>
          <textarea v-model="appealForm.evidence" data-testid="appeal-evidence" required placeholder="描述证据、频谱/拆检/铁谱等依据，以及与原标注的分歧"></textarea>
        </label>

        <p v-if="appealForm.error" class="error-text" data-testid="appeal-error">{{ appealForm.error }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="appealForm.open = false">取消</button>
          <button class="btn primary" data-testid="submit-appeal" type="submit" :disabled="appealForm.submitting">
            {{ appealForm.submitting ? '提交中…' : '发起申诉并暂停试诊凭据' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 样本申诉记录抽屉式弹窗 -->
    <div v-if="panel.open" class="modal-backdrop" data-testid="appeal-panel" @click.self="closePanel">
      <div class="modal wide" role="dialog" aria-label="样本申诉记录">
        <div class="panel-head">
          <h3>申诉记录 · {{ panel.sample?.['样本编号'] }}</h3>
          <button class="btn ghost" type="button" data-testid="close-panel" @click="closePanel">关闭</button>
        </div>
        <div v-if="panel.loading" class="muted-note">正在读取申诉与凭据…</div>
        <template v-else-if="panel.data">
          <div class="snapshot-grid">
            <div>
              <span class="snapshot-label">当前标注类型</span>
              <strong>{{ panel.sample?.['标注类型'] }}</strong>
            </div>
            <div>
              <span class="snapshot-label">样本资格</span>
              <span class="badge" :class="`badge-${panel.sample?.['样本资格'] || '正常'}`">{{ panel.sample?.['样本资格'] || '正常' }}</span>
            </div>
          </div>
          <span class="snapshot-label">样本原文（保留）</span>
          <div class="quote-block">{{ panel.sample?.['故障现象'] }}</div>

          <p v-if="!panel.data.items.length" class="empty-state">该样本还没有申诉记录，可点击表格行内「发起申诉」。</p>

          <article
            v-for="a in panel.data.items"
            :key="String(a.id)"
            class="appeal-card"
            :class="{ 'is-active': a.status === '待复核' || a.status === '复核中' }"
            :data-testid="`appeal-row-${a.id}`"
          >
            <div class="appeal-card-head">
              <span class="appeal-no" data-testid="appeal-no">{{ a['申诉编号'] }}</span>
              <span class="badge" :class="`badge-${a.status}`" data-testid="appeal-status">{{ a.status }}</span>
              <span class="badge" :class="credentialBadgeClass(a)">凭据 {{ a['关联凭据'] }}：{{ credentialStatusOf(a) }}</span>
              <span class="badge" :class="a['复核结论'] === '支持' ? 'badge-已成立' : 'badge-已驳回'" v-if="a['复核结论']">{{ a['复核结论'] }}</span>
            </div>
            <div class="appeal-meta">
              <span>争议标签：<b>{{ a['争议标签'] }}</b></span>
              <span>候选模型：{{ a['候选模型'] }}</span>
              <span>申诉人：{{ a['申诉人'] }}</span>
              <span v-if="a['复核人']">复核人：{{ a['复核人'] }}</span>
              <span v-if="a['关联试诊']">关联试诊：{{ a['关联试诊'] }}</span>
              <span>提交：{{ a['提交时间'] }}</span>
            </div>
            <div class="quote-block" data-testid="appeal-evidence-text">{{ a['证据说明'] }}</div>
            <div v-if="a['复核意见']" class="muted-note">复核意见：{{ a['复核意见'] }}</div>
            <div class="appeal-actions">
              <button
                v-if="a.status === '待复核'"
                class="btn"
                type="button"
                :data-testid="`appeal-start-${a.id}`"
                @click="beginReview(a)"
              >开始复核</button>
              <template v-if="a.status === '待复核' || a.status === '复核中'">
                <button class="btn" type="button" :data-testid="`appeal-reject-${a.id}`" @click="openReview(a, '驳回')">复核驳回</button>
                <button class="btn primary" type="button" :data-testid="`appeal-uphold-${a.id}`" @click="openReview(a, '支持')">复核支持</button>
              </template>
              <button
                v-if="a.status === '已驳回' || a.status === '已成立'"
                class="btn primary"
                type="button"
                :data-testid="`appeal-restore-${a.id}`"
                @click="restoreOne(a)"
              >恢复资格（仅解除本笔暂停）</button>
              <button
                v-if="a['关联试诊']"
                class="btn ghost"
                type="button"
                :data-testid="`appeal-trace-${a.id}`"
                @click="showTrace(a)"
              >查看模型结果详情</button>
              <span v-if="a.status === '已恢复'" class="muted-note" data-testid="appeal-restored-note">
                已于 {{ a['恢复时间'] }} 恢复，本笔争议暂停已解除
              </span>
            </div>
          </article>
        </template>
      </div>
    </div>

    <!-- 复核结论弹窗 -->
    <div v-if="reviewModal.open" class="modal-backdrop" data-testid="review-modal">
      <form class="modal narrow" @submit.prevent="submitReview">
        <h3>复核申诉 {{ reviewModal.appeal?.['申诉编号'] }}</h3>
        <p class="muted-note">复核结论：<b>{{ reviewModal.decision }}</b>。复核只记录结论，暂停凭据需再执行「恢复资格」才解除。</p>
        <label class="form-row">
          <span>复核人</span>
          <input v-model="reviewModal.reviewer" data-testid="review-reviewer" placeholder="例如：沈砚（复核负责人）" />
        </label>
        <label class="form-row">
          <span>复核意见</span>
          <textarea v-model="reviewModal.opinion" data-testid="review-opinion" placeholder="复核依据与结论说明"></textarea>
        </label>
        <p v-if="reviewModal.error" class="error-text">{{ reviewModal.error }}</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="reviewModal.open = false">取消</button>
          <button class="btn primary" data-testid="submit-review" type="submit" :disabled="reviewModal.submitting">
            {{ reviewModal.submitting ? '提交中…' : `确认${reviewModal.decision}` }}
          </button>
        </div>
      </form>
    </div>

    <!-- 试诊结果详情 / 申诉定位 -->
    <div v-if="traceModal.open" class="modal-backdrop" data-testid="trace-modal" @click.self="traceModal.open = false">
      <div class="modal wide">
        <div class="panel-head">
          <h3>实际模型结果详情 · {{ traceModal.trace?.trial?.['试诊编号'] }}</h3>
          <button class="btn ghost" type="button" @click="traceModal.open = false">关闭</button>
        </div>
        <div v-if="traceModal.loading" class="muted-note">正在读取结果详情…</div>
        <template v-else-if="traceModal.trace">
          <div class="snapshot-grid">
            <div><span class="snapshot-label">候选模型</span><strong>{{ traceModal.trace.trial['候选模型'] }}</strong></div>
            <div><span class="snapshot-label">试诊标签</span><strong>{{ traceModal.trace.trial['试诊标签'] }}</strong></div>
            <div><span class="snapshot-label">诊断结果</span><strong>{{ traceModal.trace.trial['诊断结果'] }}（置信度 {{ traceModal.trace.trial['置信度'] }}）</strong></div>
            <div><span class="snapshot-label">发起人 / 时间</span><strong>{{ traceModal.trace.trial['发起人'] }} / {{ traceModal.trace.trial['创建时间'] }}</strong></div>
          </div>
          <span class="snapshot-label">结果详情（可据此定位申诉）</span>
          <pre class="trace-box" data-testid="trace-detail">{{ traceDetailText }}</pre>
          <div v-if="traceModal.trace.appeal" class="appeal-card" data-testid="trace-appeal-card">
            <div class="appeal-card-head">
              <span class="appeal-no">{{ traceModal.trace.appeal['申诉编号'] }}</span>
              <span class="badge" :class="`badge-${traceModal.trace.appeal.status}`">{{ traceModal.trace.appeal.status }}</span>
              <span class="badge" :class="`badge-${traceModal.trace.credential?.status || ''}`">
                {{ traceModal.trace.credential?.['凭据编号'] }} · {{ traceModal.trace.credential?.status }}
              </span>
            </div>
            <div class="appeal-meta">
              <span>争议标签：{{ traceModal.trace.appeal['争议标签'] }}</span>
              <span>申诉人：{{ traceModal.trace.appeal['申诉人'] }}</span>
            </div>
            <div class="quote-block">{{ traceModal.trace.appeal['证据说明'] }}</div>
          </div>
        </template>
      </div>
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
  fileSampleAppeal,
  getTrialAppealTrace,
  listSampleAppeals,
  restoreAppeal,
  reviewAppeal,
  startReviewAppeal,
  type AppealRow,
  type AppealTrace,
  type SampleAppeals,
  type TrialRow,
} from '@/api/dispute'
import type { EntryRow } from '@/data/types'

const meta = moduleMeta('training')
const longFields = ['故障现象', '样本原文']

const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const notice = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const models = ref<EntryRow[]>([])
const trials = ref<TrialRow[]>([])
const allAppeals = ref<AppealRow[]>([])

const disputedCount = computed(() => rows.value.filter((row) => row['样本资格'] === '争议中').length)
const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === '已确认').length,
  },
  { label: '争议中样本', value: disputedCount.value },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

const candidateModels = computed(() =>
  models.value.filter((m) => (m['模型角色'] || '候选模型') === '候选模型' || String(m['部署状态']).includes('候选')),
)
const dutyModels = computed(() =>
  models.value.filter((m) => m['模型角色'] === '值班模型' || String(m['部署状态']).includes('值班')),
)

function appealCountOf(row: EntryRow): number {
  return allAppeals.value.filter((a) => String(a['样本ID']) === String(row.id)).length
}

function credentialStatusOf(a: AppealRow): string {
  const cred = panel.value.data?.credentials.find((c) => c['申诉编号'] === a['申诉编号'])
  return cred?.status || (a.status === '已恢复' ? '已解除' : '暂停中')
}
function credentialBadgeClass(a: AppealRow): string {
  return `badge-${credentialStatusOf(a)}`
}

function resetFilters() {
  filters.value = {}
  void reload()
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
    await Promise.all([reload(), loadAux()])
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
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

async function loadAux() {
  try {
    const [modelPage, trialPage, appealPage] = await Promise.all([
      listEntries('model'),
      listEntries('trial'),
      listEntries('appeal'),
    ])
    models.value = modelPage.items
    trials.value = trialPage.items as unknown as TrialRow[]
    allAppeals.value = appealPage.items as unknown as AppealRow[]
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '辅助数据读取失败'
  }
}

function flashNotice(message: string) {
  notice.value = message
  window.setTimeout(() => {
    if (notice.value === message) notice.value = ''
  }, 6000)
}

// ---- 发起申诉弹窗 ----
const appealForm = ref<{
  open: boolean
  sample: EntryRow | null
  candidateId: number | ''
  engineer: string
  evidence: string
  trialId: number | ''
  submitting: boolean
  error: string
}>({
  open: false,
  sample: null,
  candidateId: '',
  engineer: '',
  evidence: '',
  trialId: '',
  submitting: false,
  error: '',
})

const trialOptions = computed<TrialRow[]>(() => {
  const sample = appealForm.value.sample
  if (!sample) return trials.value
  return trials.value.filter(
    (t) => String(t['样本ID']) === String(sample.id) || t['样本编号'] === sample['样本编号'],
  )
})

function openAppealDialog(row: EntryRow) {
  appealForm.value = {
    open: true,
    sample: row,
    candidateId: '',
    engineer: String(row['标注人员'] ?? '算法员'),
    evidence: '',
    trialId: '',
    submitting: false,
    error: '',
  }
}

async function submitAppeal() {
  const form = appealForm.value
  form.error = ''
  if (!form.sample) return
  if (form.candidateId === '') {
    form.error = '请选择关联的候选模型（值班模型不可用于申诉暂停）'
    return
  }
  if (!form.evidence.trim()) {
    form.error = '请填写证据说明'
    return
  }
  form.submitting = true
  try {
    const result = await fileSampleAppeal(Number(form.sample.id), {
      candidate_model_id: Number(form.candidateId),
      evidence: form.evidence.trim(),
      engineer: form.engineer.trim() || '算法员',
      trial_id: form.trialId === '' ? null : Number(form.trialId),
    })
    if (!result.ok) throw new Error(result.message)
    form.open = false
    flashNotice(result.message)
    await Promise.all([reload(), loadAux()])
    if (panel.value.open && panel.value.sample && String(panel.value.sample.id) === String(form.sample.id)) {
      await refreshPanel()
    }
  } catch (error) {
    form.error = error instanceof Error ? error.message : '发起申诉失败'
  } finally {
    form.submitting = false
  }
}

// ---- 申诉记录面板 ----
const panel = ref<{ open: boolean; sample: EntryRow | null; data: SampleAppeals | null; loading: boolean }>({
  open: false,
  sample: null,
  data: null,
  loading: false,
})

async function openPanel(row: EntryRow) {
  panel.value = { open: true, sample: row, data: null, loading: true }
  await refreshPanel()
}

async function refreshPanel() {
  if (!panel.value.sample) return
  panel.value.loading = true
  try {
    panel.value.data = await listSampleAppeals(Number(panel.value.sample.id))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '申诉记录读取失败'
  } finally {
    panel.value.loading = false
  }
}

function closePanel() {
  panel.value.open = false
}

async function beginReview(a: AppealRow) {
  try {
    const result = await startReviewAppeal(a.id, { reviewer: a['复核人'] || '复核负责人' })
    if (!result.ok) throw new Error(result.message)
    flashNotice(result.message)
    await Promise.all([refreshPanel(), loadAux()])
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
    await Promise.all([refreshPanel(), loadAux(), reload()])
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
    await Promise.all([refreshPanel(), loadAux(), reload()])
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '恢复资格失败'
  }
}

// ---- 试诊结果详情反查申诉 ----
const traceModal = ref<{ open: boolean; loading: boolean; trace: AppealTrace | null }>({
  open: false,
  loading: false,
  trace: null,
})
const traceDetailText = computed(() => {
  if (!traceModal.value.trace) return ''
  return JSON.stringify(traceModal.value.trace.detail, null, 2)
})

async function showTrace(a: AppealRow) {
  let trialId = a['试诊ID']
  if ((trialId === null || trialId === undefined) && a['关联试诊']) {
    trialId = trials.value.find((t) => t['试诊编号'] === a['关联试诊'])?.id
  }
  if (!trialId) {
    errorMessage.value = '该申诉未关联可定位的试诊结果'
    return
  }
  traceModal.value = { open: true, loading: true, trace: null }
  try {
    traceModal.value.trace = await getTrialAppealTrace(Number(trialId))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '试诊详情读取失败'
  } finally {
    traceModal.value.loading = false
  }
}

onMounted(async () => {
  await Promise.all([reload(), loadAux()])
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
.cell-clamp {
  max-width: 260px;
  display: -webkit-box;
  -webkit-line-clamp: 2;
  -webkit-box-orient: vertical;
  overflow: hidden;
  white-space: normal;
  line-height: 1.5;
}
.snapshot-grid {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 10px 18px;
  margin-bottom: 4px;
}
.panel-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  margin-bottom: 10px;
}
.panel-head h3 { margin: 0; }
@media (max-width: 720px) {
  .snapshot-grid { grid-template-columns: 1fr; }
}
</style>
