<template>
  <section class="page" data-module="attribution">
    <header class="page-head">
      <div>
        <h2>归因业务联</h2>
        <p class="page-desc">
          复核员在预测结果详情里领用案件后，这里统一办理材料下载、补领和送审。业务联冻结领用时的模型版本与原类别，后到的结果只作候选。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" data-testid="refresh-slips" type="button" @click="reload">刷新业务联</button>
      </div>
    </header>

    <form class="filter-bar" @submit.prevent="claim">
      <label class="filter-item">
        <span>预测记录编号</span>
        <input v-model="claimForm.prediction_id" data-testid="claim-prediction-id" placeholder="从预测详情读取" />
      </label>
      <label class="filter-item">
        <span>复核人员</span>
        <input v-model="claimForm.reviewer" data-testid="claim-reviewer" placeholder="复核人员" />
      </label>
      <button class="btn primary" data-testid="claim" type="submit" :disabled="claiming">
        {{ claiming ? '领用中…' : '领用案件' }}
      </button>
    </form>

    <p v-if="message" :class="messageError ? 'error-text' : 'hint-text'" data-testid="attribution-message">
      {{ message }}
    </p>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th>业务联编号</th>
          <th>案例编号</th>
          <th>模型版本</th>
          <th>原类别</th>
          <th>预测记录编号</th>
          <th>复核人员</th>
          <th>待补依据</th>
          <th>当前状态</th>
          <th>办理</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="slip in slips" :key="String(slip.id)" :data-testid="`slip-${slip.id}`">
          <td>{{ slip['业务联编号'] }}</td>
          <td>{{ slip['案例编号'] }}</td>
          <td>{{ slip['模型版本'] }}</td>
          <td>{{ slip['原类别'] }}</td>
          <td>{{ slip['预测记录编号'] }}</td>
          <td>{{ slip['复核人员'] }}</td>
          <td>{{ slip['待补依据'] || '—' }}</td>
          <td>{{ slip.status }}</td>
          <td class="row-actions">
            <button class="link" type="button" :data-testid="`material-${slip.id}`" @click="download(slip)">下载材料</button>
            <button class="link" type="button" :data-testid="`accept-${slip.id}`" @click="accept(slip)">受理材料</button>
            <button class="link" type="button" :data-testid="`supplement-${slip.id}`" @click="supplement(slip)">补领材料</button>
            <button class="link" type="button" :data-testid="`pending-basis-${slip.id}`" @click="pendingBasis(slip)">登记待补依据</button>
            <button class="link" type="button" :data-testid="`submit-${slip.id}`" @click="submit(slip)">办结送审</button>
          </td>
        </tr>
        <tr v-if="!slips.length">
          <td colspan="9" class="empty-state">暂无归因业务联，可先从预测详情领用案件</td>
        </tr>
      </tbody>
    </table></div>

    <p class="status-legend">
      <span v-for="candidate in candidates" :key="String(candidate['预测记录编号'])" class="legend-item">
        {{ candidate['模型版本'] }}／{{ candidate['候选状态'] }}：{{ candidate['预测类别'] }}
      </span>
    </p>
  </section>
</template>

<script setup lang="ts">
import { onMounted, ref } from 'vue'

import {
  acceptAttributionMaterial,
  claimPrediction,
  downloadAttributionMaterial,
  listAttributionSlips,
  registerPendingBasis,
  supplementAttribution,
  submitAttribution,
} from '@/api/backend-service'
import type { AttributionSlip, AttributionCandidate } from '@/data/types'

const slips = ref<AttributionSlip[]>([])
const candidates = ref<AttributionCandidate[]>([])
const claimForm = ref({ prediction_id: '', reviewer: '' })
const claiming = ref(false)
const message = ref('')
const messageError = ref(false)

function note(text: string, isError = false) {
  message.value = text
  messageError.value = isError
}

async function reload() {
  try {
    slips.value = await listAttributionSlips()
  } catch (error) {
    note(error instanceof Error ? error.message : '业务联读取失败', true)
  }
}

async function claim() {
  claiming.value = true
  try {
    const result = await claimPrediction(Number(claimForm.value.prediction_id), claimForm.value.reviewer)
    note(result.message, !result.ok)
    candidates.value = result.candidates ?? []
    await reload()
  } catch (error) {
    note(error instanceof Error ? error.message : '领用失败', true)
  } finally {
    claiming.value = false
  }
}

async function download(slip: AttributionSlip) {
  try {
    await downloadAttributionMaterial(Number(slip.id), slip['业务联编号'])
    note(`已下载 ${slip['业务联编号']} 的材料，原件与后到结果分行`)
  } catch (error) {
    note(error instanceof Error ? error.message : '下载失败', true)
  }
}

async function accept(slip: AttributionSlip) {
  try {
    const result = await acceptAttributionMaterial(Number(slip.id))
    note(result.message, !result.ok)
  } catch (error) {
    note(error instanceof Error ? error.message : '受理失败', true)
  }
}

async function supplement(slip: AttributionSlip) {
  try {
    const result = await supplementAttribution(Number(slip.id), Number(slip['预测记录编号']))
    note(result.message, !result.ok)
    await reload()
  } catch (error) {
    note(error instanceof Error ? error.message : '补领失败', true)
  }
}

async function pendingBasis(slip: AttributionSlip) {
  try {
    const result = await registerPendingBasis(Number(slip.id), '送审资格无法核实')
    note(result.message, !result.ok)
    await reload()
  } catch (error) {
    note(error instanceof Error ? error.message : '登记待补依据失败', true)
  }
}

async function submit(slip: AttributionSlip) {
  try {
    const result = await submitAttribution(Number(slip['预测记录编号']))
    note(result.message, !result.ok)
    await reload()
  } catch (error) {
    note(error instanceof Error ? error.message : '送审失败', true)
  }
}

onMounted(reload)
</script>
