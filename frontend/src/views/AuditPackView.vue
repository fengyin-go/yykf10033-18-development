<template>
  <section class="page audit-page" data-testid="audit-pack-view">
    <header class="page-head">
      <div>
        <h2>内审稽核证据包</h2>
        <p class="page-desc">
          带报表版本与抽样依据一并归档，签认之后按原值留痕复算；贷后更正只追加待确认版本，不覆盖历史结论。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="export-pack" type="button" @click="onExport">下载审计证据包</button>
        <button class="btn" type="button" @click="reload">刷新</button>
      </div>
    </header>

    <div v-if="pack" class="stat-row">
      <article class="stat-card">
        <span class="stat-label">证据总数 / 轮次</span>
        <strong class="stat-value">{{ pack.summary.证据总数 }} · {{ pack.round['轮次编号'] }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">可立即复算</span>
        <strong class="stat-value">{{ pack.summary.可立即复算 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待签入</span>
        <strong class="stat-value">{{ pack.summary.待签入证据 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">已撤回</span>
        <strong class="stat-value">{{ pack.summary.已撤回证据 }}</strong>
      </article>
      <article class="stat-card">
        <span class="stat-label">待确认更正</span>
        <strong class="stat-value">{{ pack.pending_corrections.length }}</strong>
      </article>
    </div>

    <section v-if="pack" class="audit-meta">
      <dl class="dag-detail">
        <dt>轮次名称</dt><dd>{{ pack.round['轮次名称'] }}</dd>
        <dt>统计期间</dt><dd>{{ pack.round['统计期间'] }}</dd>
        <dt>抽样依据</dt><dd>{{ pack.round['抽样依据'] }}</dd>
        <dt>负责人 / 稽核员</dt><dd>{{ pack.round['负责人'] }} / {{ pack.round['稽核员'] }}</dd>
      </dl>
    </section>

    <section v-if="pack?.summary.暂不可复算.length" class="cross-module-section">
      <h3>暂不可复算 / 待接入</h3>
      <p v-for="b in pack.summary.暂不可复算" :key="b.evidence_no" class="flow-tip">
        <span class="flow-arrow">{{ b.evidence_no }}（{{ b.报表名称 }}）</span>
        <span class="flow-label">{{ b.原因 }}</span>
      </p>
    </section>

    <h3 class="section-title">证据清单（每条绑定轮次、审批版本与抽样依据）</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th>证据编号</th>
          <th>报表 / 统计周期</th>
          <th>审批版本</th>
          <th>版本快照（原值）</th>
          <th>待确认更正</th>
          <th>证据状态</th>
          <th>回执编号</th>
          <th>可复算</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in items" :key="item.evidence_id" :data-testid="`evidence-${item.evidence_id}`">
          <td>
            {{ item.evidence_no }}
            <small class="cell-sub">{{ item.抽样说明 }}</small>
          </td>
          <td>
            {{ item.报表名称 }}
            <small class="cell-sub">{{ item.报表统计周期 }}</small>
          </td>
          <td>
            <span v-if="item.版本号">{{ item.版本号 }}（{{ item.版本状态 }}）</span>
            <span v-else class="muted">未绑定</span>
            <small class="cell-sub">期间：{{ item.版本统计期间 ?? '—' }}</small>
          </td>
          <td>
            <span v-if="item.版本快照" v-for="(v, k) in item.版本快照" :key="k" class="snapshot-chip">
              {{ k }}={{ v }}
            </span>
            <span v-else class="muted">—</span>
          </td>
          <td>
            <template v-if="item.待确认更正">
              <span v-for="(v, k) in item.待确认更正.快照字段" :key="k" class="snapshot-chip pending">
                {{ item.待确认更正.version }} {{ k }}={{ v }}
              </span>
            </template>
            <span v-else class="muted">无</span>
          </td>
          <td>
            <span :class="['status-pill', item.已撤回 ? 'off' : '']">{{ item.证据状态 }}</span>
            <small class="cell-sub">待办：{{ item.复算待办状态 ?? '—' }}</small>
          </td>
          <td>{{ item.回执编号 ?? '—' }}</td>
          <td>{{ item.可立即复算 ? '是' : '否' }}</td>
          <td class="row-actions">
            <button
              v-if="item.证据状态 === '待签入'"
              class="link" type="button"
              :data-testid="`signin-${item.evidence_id}`"
              @click="onSignIn(item.evidence_id)"
            >签入本轮</button>
            <button
              v-if="item.回执编号"
              class="link" type="button"
              :data-testid="`recalc-${item.evidence_id}`"
              @click="onRecalc(item)"
            >凭回执复算</button>
            <button
              v-if="!item.已撤回 && item.证据状态 !== '待签入'"
              class="link danger" type="button"
              @click="onWithdraw(item.evidence_id)"
            >撤回</button>
          </td>
        </tr>
      </tbody>
    </table>

    <section v-if="pack?.pending_corrections.length" class="correction-section">
      <h3 class="section-title">待确认的贷后更正（确认前不覆盖任何已签认数据）</h3>
      <table class="data-table">
        <thead>
          <tr><th>版本ID</th><th>报表</th><th>版本</th><th>更正后快照</th><th>说明</th><th>操作</th></tr>
        </thead>
        <tbody>
          <tr v-for="c in pack.pending_corrections" :key="String(c.id)">
            <td>{{ c.id }}</td>
            <td>{{ c['报表名称'] }}</td>
            <td>{{ c.version }}（{{ c['统计周期'] }}）</td>
            <td>
              <span v-for="(v, k) in c['快照字段']" :key="k" class="snapshot-chip pending">
                {{ k }}={{ v }}
              </span>
            </td>
            <td>{{ c['版本说明'] }}</td>
            <td class="row-actions">
              <button class="link" type="button" :data-testid="`confirm-${c.id}`" @click="onConfirm(Number(c.id))">
                确认更正
              </button>
            </td>
          </tr>
        </tbody>
      </table>
    </section>

    <h3 class="section-title">复算待办（同步接收报表统计期间，内审结果回写）</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th>待办ID</th><th>回执编号</th><th>统计期间</th><th>指标</th><th>原值</th>
          <th>复算值</th><th>状态</th><th>最近结果</th><th>复算时间</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="t in todos" :key="String(t.id)">
          <td>{{ t.id }}</td>
          <td>{{ t['回执编号'] }}</td>
          <td>{{ t['统计期间'] }}</td>
          <td>{{ t['指标字段'] }}</td>
          <td>{{ t['原值'] }}</td>
          <td>{{ t['复算值'] ?? '—' }}</td>
          <td><span class="status-pill" :class="String(t.status).includes('失败') || String(t.status).includes('异常') ? 'off' : ''">{{ t.status }}</span></td>
          <td>{{ t['最近结果'] ?? '—' }}</td>
          <td>{{ t['最近复算时间'] ?? '—' }}</td>
        </tr>
      </tbody>
    </table>

    <footer class="page-foot">
      <span>证据包导出时间：{{ pack?.exported_at ?? '—' }}</span>
      <span v-if="message" :class="messageError ? 'error-text' : 'ok-text'">{{ message }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  confirmCorrection,
  downloadEvidencePack,
  fetchEvidencePack,
  recalcByReceipt,
  signInEvidence,
  withdrawEvidence,
  type EvidencePack,
  type PackItem,
} from '@/api/audit-service'

const pack = ref<EvidencePack | null>(null)
const message = ref('')
const messageError = ref(false)

const items = computed<PackItem[]>(() => pack.value?.items ?? [])
const todos = computed<Record<string, unknown>[]>(() => pack.value?.recalc_todo ?? [])

function notify(text: string, isError = false) {
  message.value = text
  messageError.value = isError
}

async function reload() {
  try {
    pack.value = await fetchEvidencePack(1)
  } catch (error) {
    notify(error instanceof Error ? error.message : '证据包读取失败', true)
  }
}

async function onExport() {
  try {
    await downloadEvidencePack(1)
    notify('审计证据包（含报表版本与抽样依据）已下载')
  } catch (error) {
    notify(error instanceof Error ? error.message : '导出失败', true)
  }
}

async function onSignIn(evidenceId: number) {
  try {
    const result = await signInEvidence(evidenceId)
    notify(result.message, !result.ok)
    await reload()
  } catch (error) {
    notify(error instanceof Error ? error.message : '签入失败', true)
  }
}

async function onWithdraw(evidenceId: number) {
  const reason = window.prompt('请输入撤回原因（撤回后不能再签入本轮，历史回执仍可复算）', '材料补齐后重抽')
  if (reason === null) return
  try {
    const result = await withdrawEvidence(evidenceId, reason)
    notify(result.message, !result.ok)
    await reload()
  } catch (error) {
    notify(error instanceof Error ? error.message : '撤回失败', true)
  }
}

async function onRecalc(item: PackItem) {
  if (!item.回执编号) return
  const period = window.prompt(
    `凭回执 ${item.回执编号} 复算，统计期间默认取证据绑定版本（${item.版本统计期间 ?? ''}）；可输入期间核对：`,
    String(item.版本统计期间 ?? ''),
  )
  if (period === null) return
  try {
    const result = await recalcByReceipt(item.回执编号, period || undefined)
    notify(result.message, !result.ok)
    await reload()
  } catch (error) {
    notify(error instanceof Error ? error.message : '复算失败', true)
  }
}

async function onConfirm(versionId: number) {
  if (!window.confirm('确认更正后将回写报表当前值；历史证据仍按原版本留痕，是否继续？')) return
  try {
    const result = await confirmCorrection(versionId)
    notify(result.message, !result.ok)
    await reload()
  } catch (error) {
    notify(error instanceof Error ? error.message : '确认失败', true)
  }
}

onMounted(reload)
</script>

<style scoped>
.audit-page .section-title { font-size: 15px; margin: 18px 0 8px; }
.audit-meta { background: #fff; border: 1px solid var(--border); border-radius: 8px; margin-bottom: 12px; }
.cell-sub { display: block; color: var(--muted); font-size: 11px; margin-top: 2px; }
.muted { color: var(--muted); }
.snapshot-chip {
  display: inline-block; background: #eef2ff; border: 1px solid #c7d2fe;
  border-radius: 999px; padding: 1px 8px; font-size: 11px; margin: 1px 4px 1px 0; white-space: nowrap;
}
.snapshot-chip.pending { background: #fff7ed; border-color: #fdba74; }
.status-pill {
  display: inline-block; padding: 2px 8px; border-radius: 999px; font-size: 12px;
  background: #dcfce7; color: #166534;
}
.status-pill.off { background: #fee2e2; color: #991b1b; }
.link.danger { color: #b42318; }
.correction-section { background: #fff7ed; border: 1px solid #fdba74; border-radius: 8px; padding: 10px 12px; margin: 14px 0; }
.ok-text { color: #166534; }
</style>
