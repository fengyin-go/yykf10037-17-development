<template>
  <section class="page" data-testid="shelter-handling">
    <header class="page-head">
      <div>
        <h2>避难场所办理</h2>
        <p class="page-desc">
          按班次核对准备依据联、纳入的预警编号与已安排家庭；收人和关场以当前有效预警为准。
        </p>
      </div>
      <div class="page-actions">
        <label class="shift-picker">
          <span>班次</span>
          <select v-model.number="shiftId" data-testid="shift-select" @change="reload">
            <option v-for="shift in shifts" :key="shift.id" :value="shift.id">
              {{ shift.班次 }}（{{ shift.状态 }}）
            </option>
          </select>
        </label>
        <button class="btn" data-testid="refresh" type="button" @click="reload">刷新</button>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="reload">
      <label class="filter-item">
        <span>场所编号</span>
        <input v-model.number="shelterId" data-testid="shelter-id" type="number" min="1" />
      </label>
      <button class="btn" data-testid="load" type="submit">打开办理页</button>
    </form>

    <p v-if="errorMessage" class="error-text" data-testid="handling-error">{{ errorMessage }}</p>

    <template v-if="view">
      <div class="stat-row">
        <article class="stat-card">
          <span class="stat-label">场所</span>
          <strong class="stat-value">{{ view.场所.场所名称 }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">状态（{{ view.数据来源 }}）</span>
          <strong class="stat-value" data-testid="shelter-status">{{ view.场所状态 }}</strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">纳入预警编号</span>
          <strong class="stat-value" data-testid="shelter-warnings">
            {{ view.纳入预警编号.join('、') || '无' }}
          </strong>
        </article>
        <article class="stat-card">
          <span class="stat-label">与上个班一致</span>
          <strong class="stat-value" data-testid="shift-consistent">
            {{ view.与上个班一致 === null ? '—' : view.与上个班一致 ? '一致' : '不一致' }}
          </strong>
        </article>
      </div>

      <p class="status-legend">
        <span class="legend-item">本班：{{ view.班次.班次 }}</span>
        <span class="legend-item">上个班状态：{{ view.上个班状态 ?? '—' }}</span>
        <span class="legend-item">
          上个班纳入预警：{{ (view.上个班纳入预警编号 || []).join('、') || '—' }}
        </span>
        <span class="legend-item" data-testid="reconciled">
          对账纳入预警：{{ view.对账纳入预警编号.join('、') || '—' }}
        </span>
      </p>

      <section class="handling-grid">
        <div class="handling-card">
          <h3>资格核对</h3>
          <ul class="check-list">
            <li :class="{ ok: view.资格.可接纳 }" data-testid="can-admit">
              收人：{{ view.资格.可接纳 ? '可接纳' : '不可接纳' }}
            </li>
            <li :class="{ ok: view.资格.可结束准备 }" data-testid="can-end">
              结束准备：{{ view.资格.可结束准备 ? '可结束' : '不可结束' }}
            </li>
            <li :class="{ ok: view.资格.可关闭 }" data-testid="can-close">
              关场：{{ view.资格.可关闭 ? '可关闭' : '不可关闭' }}
            </li>
          </ul>
          <ul v-if="blockingReasons.length" class="reason-list" data-testid="blocking-reasons">
            <li v-for="reason in blockingReasons" :key="reason">{{ reason }}</li>
          </ul>
        </div>

        <div class="handling-card">
          <h3>登记准备依据</h3>
          <form class="inline-form" @submit.prevent="submitBasis">
            <label>
              <span>预警编号</span>
              <input v-model="basisForm.warning_no" data-testid="basis-warning-no" placeholder="按预警来历填写" />
            </label>
            <label>
              <span>依据说明</span>
              <input v-model="basisForm.basis" data-testid="basis-note" placeholder="值班员登记的准备依据" />
            </label>
            <button class="btn primary" data-testid="submit-basis" type="submit">生成依据联</button>
          </form>
          <p class="hint">影响范围不包含本场所的预警不能生成准备资格。</p>
        </div>

        <div class="handling-card">
          <h3>进门登记</h3>
          <form class="inline-form" @submit.prevent="submitAdmission">
            <label>
              <span>家庭</span>
              <input v-model="admissionForm.family" data-testid="family" required />
            </label>
            <label>
              <span>人数</span>
              <input v-model.number="admissionForm.people" data-testid="people" type="number" min="1" />
            </label>
            <label>
              <span>依据联</span>
              <select v-model="admissionForm.slip_no" data-testid="slip-no">
                <option value="">自动选择最新生效依据联</option>
                <option v-for="slip in activeSlips" :key="slip.id" :value="slip.依据联编号">
                  {{ slip.依据联编号 }}（{{ slip.预警编号 }}）
                </option>
              </select>
            </label>
            <button class="btn primary" data-testid="submit-admission" type="submit">办理进门</button>
          </form>
        </div>
      </section>

      <h3>准备依据联</h3>
      <table class="data-table" data-testid="basis-table">
        <thead>
          <tr>
            <th>依据联编号</th><th>预警编号</th><th>来源</th><th>接收资格</th>
            <th>状态</th><th>登记班次</th><th>已安排家庭</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="slip in view.准备依据联" :key="slip.id" :data-testid="`basis-${slip.依据联编号}`">
            <td>{{ slip.依据联编号 }}</td>
            <td>{{ slip.预警编号 }}</td>
            <td>{{ slip.来源 }}</td>
            <td>{{ slip.接收资格 }}</td>
            <td>{{ slip.状态 }}{{ slip.当前有效 ? '（有效）' : '' }}</td>
            <td>{{ slip.班次 }}</td>
            <td>
              <span v-for="family in slip.安排家庭" :key="family.家庭" class="family-tag">
                {{ family.家庭 }}（{{ family.预警编号 }}）
              </span>
              <span v-if="!slip.安排家庭.length">—</span>
            </td>
          </tr>
          <tr v-if="!view.准备依据联.length">
            <td colspan="7" class="empty-state">暂无准备依据联</td>
          </tr>
        </tbody>
      </table>

      <h3>已安排家庭</h3>
      <table class="data-table" data-testid="admission-table">
        <thead>
          <tr><th>家庭</th><th>人数</th><th>状态</th><th>进门时间</th><th>依据联编号</th><th>预警编号</th></tr>
        </thead>
        <tbody>
          <tr v-for="family in view.已安排家庭" :key="family.id">
            <td>{{ family.家庭 }}</td>
            <td>{{ family.人数 }}</td>
            <td>{{ family.状态 }}</td>
            <td>{{ family.进门时间 }}</td>
            <td>{{ family.依据联编号 }}</td>
            <td>{{ family.预警编号 }}</td>
          </tr>
          <tr v-if="!view.已安排家庭.length">
            <td colspan="6" class="empty-state">暂无安排家庭</td>
          </tr>
        </tbody>
      </table>
    </template>

    <footer class="page-foot">
      <span v-if="actionMessage" data-testid="action-message">{{ actionMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  getShelterHandling,
  listShifts,
  registerAdmission,
  registerBasis,
} from '@/api/backend-service'
import type { ShelterHandlingView } from '@/api/backend-service'

type Shift = { id: number; 班次: string; 状态: string; 值班员: string }

const shifts = ref<Shift[]>([])
const shiftId = ref<number | undefined>(undefined)
const shelterId = ref(1)
const view = ref<ShelterHandlingView | null>(null)
const errorMessage = ref('')
const actionMessage = ref('')
const basisForm = ref({ warning_no: '', basis: '' })
const admissionForm = ref({ family: '', people: 1, slip_no: '' })

const activeSlips = computed(() =>
  (view.value?.准备依据联 ?? []).filter((slip) => slip.当前有效),
)

const blockingReasons = computed(() => {
  const reasons = view.value?.资格?.不满足原因
  if (!reasons) return []
  return [...(reasons.关闭 ?? []), ...(reasons.结束准备 ?? [])]
})

async function reload() {
  errorMessage.value = ''
  actionMessage.value = ''
  try {
    view.value = await getShelterHandling(shelterId.value, shiftId.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办理页读取失败'
  }
}

async function submitBasis() {
  errorMessage.value = ''
  try {
    const result = await registerBasis(shelterId.value, {
      warning_no: basisForm.value.warning_no || undefined,
      basis: basisForm.value.basis,
      shift_id: shiftId.value,
    })
    actionMessage.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记准备依据失败'
  }
}

async function submitAdmission() {
  errorMessage.value = ''
  try {
    const result = await registerAdmission(shelterId.value, {
      family: admissionForm.value.family,
      people: admissionForm.value.people,
      slip_no: admissionForm.value.slip_no || undefined,
    })
    actionMessage.value = result.message
    if (!result.ok) errorMessage.value = result.message
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '办理进门失败'
  }
}

onMounted(async () => {
  try {
    shifts.value = await listShifts()
    const current = shifts.value.find((shift) => shift.状态 === '值班中')
    shiftId.value = current?.id ?? shifts.value[shifts.value.length - 1]?.id
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '班次读取失败'
  }
  await reload()
})
</script>

<style scoped>
.shift-picker span { font-size: 12px; color: var(--muted); margin-right: 6px; }
.shift-picker select { padding: 6px 10px; border: 1px solid var(--border); border-radius: 6px; }
.handling-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(280px, 1fr)); gap: 12px; margin-bottom: 16px; }
.handling-card { background: #fff; border: 1px solid var(--border); border-radius: 8px; padding: 12px; }
.handling-card h3 { margin: 0 0 8px; font-size: 14px; }
.check-list { list-style: none; padding: 0; margin: 0 0 8px; font-size: 13px; }
.check-list li { padding: 2px 0; color: #b42318; }
.check-list li.ok { color: #067647; }
.reason-list { margin: 0; padding-left: 18px; font-size: 12px; color: #b42318; }
.inline-form { display: flex; flex-direction: column; gap: 8px; }
.inline-form span { display: block; font-size: 12px; color: var(--muted); }
.inline-form input, .inline-form select { width: 100%; padding: 6px 8px; border: 1px solid var(--border); border-radius: 6px; }
.hint { font-size: 12px; color: var(--muted); margin: 8px 0 0; }
.family-tag { display: inline-block; margin: 2px 4px 2px 0; padding: 1px 6px; background: #eef2ff; border-radius: 4px; font-size: 12px; }
</style>
