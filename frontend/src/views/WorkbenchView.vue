<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button
          v-if="meta.dispatch"
          class="btn primary"
          data-testid="open-dispatch"
          type="button"
          @click="openDispatch"
        >
          {{ meta.dispatch.label }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div v-if="meta.dispatch" class="dispatch-hint">
      <span>勾选多个{{ meta.entity }}后点击「{{ meta.dispatch.label }}」，按班次一次提交。</span>
      <span class="legend-item">
        已勾选 {{ selectedCodes.length }} 个坑槽，预填 {{ selectedBags }} 袋
      </span>
      <button class="link" type="button" data-testid="clear-selection" @click="clearSelection">
        清空勾选
      </button>
    </div>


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
    </p>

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
          <th v-if="meta.dispatch" class="select-column">派工选择</th>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-if="meta.dispatch" class="select-column">
            <input
              type="checkbox"
              :data-testid="`dispatch-select-${row.id}`"
              :checked="selectedIds.includes(Number(row.id))"
              @change="toggleSelection(row)"
            />
          </td>
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="runAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="meta.receiptEntry"
              class="link"
              type="button"
              :data-testid="`receipts-${row.id}`"
              @click="openReceipts(row)"
            >
              查看派工回执
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2 + (meta.dispatch ? 1 : 0)" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <section v-if="receiptPanel" class="receipt-panel" data-testid="receipt-panel">
      <header class="receipt-head">
        <h3>派工回执 · {{ receiptPanel['方案编号'] }}</h3>
        <button class="btn" type="button" data-testid="close-receipts" @click="receiptPanel = null">
          关闭
        </button>
      </header>
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">实领用量</span>
          <strong class="stat-value">{{ receiptPanel['实领用量'] }} 袋</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">尚余用料</span>
          <strong class="stat-value">{{ receiptPanel['尚余用料'] }} 袋</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">有效回执</span>
          <strong class="stat-value">{{ receiptPanel.receipts.length }} 份</strong>
        </article>
      </div>
      <div class="table-scroll"><table class="data-table">
        <thead>
          <tr><th>坑槽编号</th><th>作业轮次</th><th>领取袋数</th><th>回执号</th><th>班次</th></tr>
        </thead>
        <tbody>
          <tr v-for="receipt in receiptPanel.receipts" :key="receipt['回执号']">
            <td>{{ receipt['坑槽编号'] }}</td>
            <td>{{ receipt['作业轮次'] }}</td>
            <td>{{ receipt['领取袋数'] }}</td>
            <td>{{ receipt['回执号'] }}</td>
            <td>{{ receipt['班次'] }}</td>
          </tr>
          <tr v-if="!receiptPanel.receipts.length">
            <td colspan="5" class="empty-state">还没有有效派工回执</td>
          </tr>
        </tbody>
      </table></div>
      <div class="receipt-missing">
        <h4>未派出坑槽</h4>
        <ul>
          <li v-for="item in receiptPanel['未派出坑槽']" :key="item['坑槽编号']">
            {{ item['坑槽编号'] }} · 需 {{ item['所需袋数'] }} 袋 · {{ item['未派出原因'] || '尚未派工' }}
          </li>
          <li v-if="!receiptPanel['未派出坑槽'].length">无</li>
        </ul>
        <button
          class="btn primary"
          type="button"
          data-testid="register-receipts"
          :disabled="!receiptPanel.receipts.length || registering"
          @click="applyReceipts"
        >
          {{ registering ? '登记中…' : '按实际回执登记养护方案' }}
        </button>
      </div>
    </section>

    <div v-if="showDispatch && meta.dispatch" class="modal-backdrop" data-testid="dispatch-modal">
      <form class="modal" @submit.prevent="submitDispatch">
        <h3>{{ meta.dispatch.label }}</h3>
        <label class="create-field">
          <span>班次</span>
          <input v-model="dispatchForm.shift" data-testid="dispatch-shift" required />
        </label>
        <label class="create-field">
          <span>本车袋数</span>
          <input v-model.number="dispatchForm.capacity" data-testid="dispatch-capacity" type="number" min="0" required />
        </label>
        <label class="create-field">
          <span>养护方案编号</span>
          <input v-model="dispatchForm.planCode" data-testid="dispatch-plan" placeholder="如 REPA-0004" required />
        </label>
        <label class="create-field">
          <span>批次号（网络恢复后重投原批次可填同一批次号）</span>
          <input v-model="dispatchForm.batchId" data-testid="dispatch-batch" />
        </label>
        <div class="dispatch-lines">
          <h4>本次勾选的坑槽</h4>
          <label v-for="item in dispatchForm.potholes" :key="item.code" class="dispatch-line">
            <span class="dispatch-code">{{ item.code }}</span>
            <span class="dispatch-closure" :class="{ closed: item.closed }">
              {{ item.closed ? '已取得临时封闭' : '未取得临时封闭' }}
            </span>
            <input
              v-model.number="item.bags"
              type="number"
              min="0"
              :data-testid="`dispatch-bags-${item.code}`"
            />
            <span class="dispatch-unit">袋</span>
          </label>
          <p v-if="!dispatchForm.potholes.length" class="empty-state">
            尚未勾选坑槽，请先在列表中勾选要派工的坑槽。
          </p>
        </div>
        <p class="dispatch-preview">
          合计 {{ dispatchTotal }} 袋 / 本车 {{ dispatchForm.capacity }} 袋
        </p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showDispatch = false">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-dispatch" :disabled="dispatching || !dispatchForm.potholes.length">
            {{ dispatching ? '提交中…' : '提交派工' }}
          </button>
        </div>
      </form>
    </div>

    <section v-if="dispatchResult" class="dispatch-result" data-testid="dispatch-result">
      <header class="receipt-head">
        <h3>派工结果 · 批次 {{ dispatchResult.batch?.['批次号'] }}</h3>
        <div class="page-actions">
          <button
            v-if="dispatchResult.entry"
            class="btn primary"
            type="button"
            data-testid="continue-plan"
            @click="continuePlan"
          >
            去养护方案按回执继续办
          </button>
          <button class="btn" type="button" data-testid="close-dispatch-result" @click="dispatchResult = null">
            关闭
          </button>
        </div>
      </header>
      <p :class="dispatchResult.ok ? 'legend-item' : 'error-text'">{{ dispatchResult.message }}</p>
      <ul>
        <li v-for="receipt in dispatchResult.receipts" :key="receipt['回执号']" class="receipt-ok">
          {{ receipt['坑槽编号'] }} 已派出 {{ receipt['领取袋数'] }} 袋 · 回执 {{ receipt['回执号'] }}
        </li>
        <li v-for="item in dispatchResult['未派出']" :key="item['坑槽编号']" class="receipt-miss">
          {{ item['坑槽编号'] }} 未派出：{{ item['原因'] }}
        </li>
      </ul>
      <p class="legend-item">
        实领 {{ dispatchResult['实领用量'] }} 袋，尚余 {{ dispatchResult['尚余用料'] }} 袋。
        已回写养护方案 {{ dispatchResult.entry?.['方案编号'] }} 的派工清单。
      </p>
    </section>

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

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'

import {
  createEntry,
  dispatchPotholes,
  downloadEntries,
  listEntries,
  loadPlanReceipts,
  moduleMeta,
  registerPlanReceipts,
  runAction as applyAction,
} from '@/api/backend-service'
import type { DispatchResult, EntryRow, PlanReceipts } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const router = useRouter()
const meta = moduleMeta(props.moduleKey)
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})

const selectedIds = ref<number[]>([])
const showDispatch = ref(false)
const dispatching = ref(false)
const dispatchResult = ref<DispatchResult | null>(null)
const dispatchForm = ref({
  shift: '',
  capacity: meta.dispatch?.capacityDefault ?? 0,
  planCode: '',
  batchId: '',
  potholes: [] as { code: string; bags: number; closed: boolean }[],
})
const receiptPanel = ref<PlanReceipts | null>(null)
const registering = ref(false)

const selectedCodes = computed(() =>
  rows.value
    .filter((row) => selectedIds.value.includes(Number(row.id)))
    .map((row) => String(row[meta.dispatch?.defaults.pothole ?? '坑槽编号'])),
)
const selectedBags = computed(() =>
  rows.value
    .filter((row) => selectedIds.value.includes(Number(row.id)))
    .reduce((sum, row) => sum + Number(row[meta.dispatch?.defaults.bags ?? '所需袋数'] ?? 0), 0),
)
const dispatchTotal = computed(() =>
  dispatchForm.value.potholes.reduce((sum, item) => sum + Number(item.bags || 0), 0),
)

function isClosed(value: unknown): boolean {
  if (typeof value === 'boolean') return value
  const text = String(value ?? '').trim()
  if (!text) return false
  if (['未', '否', '无', '拒', '申请', '审批', '待', '驳回'].some((word) => text.includes(word))) return false
  return ['已封闭', '已取得', '已批准', '取得', '同意'].some((word) => text.includes(word))
}

function toggleSelection(row: EntryRow) {
  const id = Number(row.id)
  selectedIds.value = selectedIds.value.includes(id)
    ? selectedIds.value.filter((item) => item !== id)
    : [...selectedIds.value, id]
}

function clearSelection() {
  selectedIds.value = []
}

function openDispatch() {
  const defaults = meta.dispatch?.defaults
  if (!defaults) return
  dispatchForm.value.potholes = rows.value
    .filter((row) => selectedIds.value.includes(Number(row.id)))
    .map((row) => ({
      code: String(row[defaults.pothole] ?? ''),
      bags: Number(row[defaults.bags] ?? 1),
      closed: isClosed(row[defaults.closure]),
    }))
  dispatchResult.value = null
  errorMessage.value = ''
  showDispatch.value = true
}

async function submitDispatch() {
  dispatching.value = true
  errorMessage.value = ''
  try {
    const result = await dispatchPotholes({
      shift: dispatchForm.value.shift,
      capacity: Number(dispatchForm.value.capacity),
      planCode: dispatchForm.value.planCode,
      batchId: dispatchForm.value.batchId || undefined,
      potholes: dispatchForm.value.potholes.map((item) => ({ code: item.code, bags: Number(item.bags) })),
    })
    dispatchResult.value = result
    showDispatch.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '派工失败'
  } finally {
    dispatching.value = false
  }
}

function continuePlan() {
  const planId = Number(dispatchResult.value?.entry?.id ?? 0)
  router.push({ path: `/repair`, query: planId ? { plan: String(planId) } : {} })
}

async function openReceipts(row: EntryRow) {
  errorMessage.value = ''
  try {
    receiptPanel.value = await loadPlanReceipts(Number(row.id))
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '派工回执读取失败'
  }
}

async function applyReceipts() {
  if (!receiptPanel.value) return
  registering.value = true
  errorMessage.value = ''
  try {
    const plan = rows.value.find((row) => String(row['方案编号']) === receiptPanel.value?.['方案编号'])
    if (!plan) throw new Error('当前列表里找不到对应养护方案')
    const result = await registerPlanReceipts(Number(plan.id))
    if (!result.ok) throw new Error(result.message)
    receiptPanel.value = await loadPlanReceipts(Number(plan.id))
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记派工回执失败'
  } finally {
    registering.value = false
  }
}

const stats = computed(() => [
  { label: meta.metrics[0], value: total.value },
  { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
  {
    label: meta.metrics[2],
    value: rows.value.filter((row) => row.status === (meta.statuses.includes('已确认') ? '已确认' : meta.statuses[meta.statuses.length - 1])).length,
  },
])
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)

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

async function runAction(action: string, row: EntryRow) {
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
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(async () => {
  await reload()
  const planId = Number(router.currentRoute.value.query.plan ?? 0)
  if (meta.receiptEntry && planId > 0) {
    const plan = rows.value.find((row) => Number(row.id) === planId)
    if (plan) await openReceipts(plan)
  }
})
</script>
