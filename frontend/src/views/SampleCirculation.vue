<template>
  <section class="page" data-module="sample-circulation">
    <header class="page-head">
      <div>
        <h2>样本查借流转</h2>
        <p class="page-desc">
          检索历史样本中真正仍有实物、仍可借阅的档案；同编号样本按站点分别定位，
          只有本单位授权保管员能确认交接，移库后沿原查借单续办。
        </p>
      </div>
      <div class="page-actions">
        <button class="btn" type="button" @click="reloadAll">刷新数据</button>
      </div>
    </header>

    <p v-if="message" class="error-text">{{ message }}</p>

    <!-- 一、可借阅检索 -->
    <h3 class="section-title">一、可借阅样本检索（仅显示实物在库）</h3>
    <form class="filter-bar" @submit.prevent="loadAvailable">
      <label class="filter-item">
        <span>样本编号</span>
        <input v-model="query.no" data-testid="search-no" placeholder="如 Q17" />
      </label>
      <label class="filter-item">
        <span>保管站点</span>
        <input v-model="query.station" data-testid="search-station" placeholder="甲站 / 乙站 / 丙站" />
      </label>
      <button class="btn primary" data-testid="search-btn" type="submit">检索</button>
      <button class="btn ghost" type="button" @click="resetSearch">重置条件</button>
    </form>
    <table class="data-table">
      <thead>
        <tr>
          <th>ID</th>
          <th>样本编号</th>
          <th>样本类型</th>
          <th>归属站点（不可变）</th>
          <th>当前保管点</th>
          <th>实物状态</th>
          <th>采集地点</th>
          <th>操作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in available" :key="String(row.id)" data-testid="available-row">
          <td>{{ row.id }}</td>
          <td>{{ row['样本编号'] }}</td>
          <td>{{ row['样本类型'] }}</td>
          <td>{{ row['归属站点'] }}</td>
          <td>{{ row['当前保管点'] }}</td>
          <td>{{ row['实物状态'] }}</td>
          <td>{{ row['采集地点'] }}</td>
          <td class="row-actions">
            <button class="link" type="button" @click="openDetail(row.id)">档案回查</button>
            <button class="link" type="button" @click="openLoanForm(row)">办理查借</button>
            <button class="link" type="button" @click="openTransferForm(row)">登记移库</button>
          </td>
        </tr>
        <tr v-if="!available.length">
          <td colspan="8" class="empty-state">没有符合条件的在库可借阅样本</td>
        </tr>
      </tbody>
    </table>

    <!-- 二、查借单 -->
    <h3 class="section-title">二、样本查借单（移库后沿原申请续办）</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th>单号</th>
          <th>样本</th>
          <th>申请站点</th>
          <th>原属站点</th>
          <th>申请人</th>
          <th>状态</th>
          <th>发放站点/保管员</th>
          <th>办理</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="loan in loans" :key="String(loan.id)" :data-testid="`loan-row-${loan.id}`">
          <td>#{{ loan.id }}</td>
          <td>{{ loan['样本编号'] }}（记录{{ loan.sample_id }}）</td>
          <td>{{ loan['申请站点'] }}</td>
          <td>{{ loan['原属站点'] }}</td>
          <td>{{ loan['申请人'] }}</td>
          <td>{{ loan.status }}</td>
          <td>
            <template v-if="loan['发放时间']">
              {{ loan['发放站点'] }}·{{ loan['发放保管员'] }}
            </template>
            <template v-else>—</template>
          </td>
          <td class="row-actions">
            <button
              v-if="loan.status === '待受理'"
              class="link"
              type="button"
              @click="openStationForm('accept', loan.id)"
            >
              受理
            </button>
            <button
              v-if="loan.status === '已受理'"
              class="link"
              type="button"
              @click="openStationForm('issue', loan.id)"
            >
              登记发放
            </button>
          </td>
        </tr>
      </tbody>
    </table>

    <!-- 三、移库单 -->
    <h3 class="section-title">三、移库单（签收只改保管点，不改归属站点）</h3>
    <table class="data-table">
      <thead>
        <tr>
          <th>单号</th>
          <th>样本</th>
          <th>调出站点</th>
          <th>调入站点</th>
          <th>状态</th>
          <th>签收站点/保管员</th>
          <th>办理</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="tr in transfers" :key="String(tr.id)" :data-testid="`transfer-row-${tr.id}`">
          <td>#{{ tr.id }}</td>
          <td>{{ tr['样本编号'] }}（记录{{ tr.sample_id }}）</td>
          <td>{{ tr['调出站点'] }}</td>
          <td>{{ tr['调入站点'] }}</td>
          <td>{{ tr.status }}</td>
          <td>
            <template v-if="tr['签收时间']">
              {{ tr['签收站点'] }}·{{ tr['签收保管员'] }}
            </template>
            <template v-else>—</template>
          </td>
          <td class="row-actions">
            <button
              v-if="tr.status === '待受理'"
              class="link"
              type="button"
              @click="openStationForm('accept-transfer', tr.id)"
            >
              调出站受理
            </button>
            <button
              v-if="tr.status !== '已签收'"
              class="link"
              type="button"
              @click="openStationForm('receive', tr.id)"
            >
              调入站签收
            </button>
          </td>
        </tr>
      </tbody>
    </table>

    <!-- 四、科研合作跟踪进度 -->
    <h3 class="section-title">四、科研合作「跟踪进度」（收到实际发放签字才采纳）</h3>
    <div class="page-actions">
      <label class="filter-item">
        <span>合作项目 ID</span>
        <input v-model.number="projectId" data-testid="project-id" type="number" />
      </label>
      <button class="btn" type="button" @click="loadTrack">回查跟踪</button>
      <button class="btn primary" data-testid="run-track" type="button" @click="runTrack">
        执行跟踪进度
      </button>
    </div>
    <table v-if="track" class="data-table">
      <thead>
        <tr>
          <th>查借单</th>
          <th>样本</th>
          <th>申请站点</th>
          <th>原属站点</th>
          <th>当前保管点</th>
          <th>查借单状态</th>
          <th>仅移库签收</th>
          <th>本期结论</th>
          <th>已确认采纳</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="item in track.items" :key="String(item.loan_id)" :data-testid="`track-row-${item.loan_id}`">
          <td>#{{ item.loan_id }}</td>
          <td>{{ item['样本编号'] }}</td>
          <td>{{ item['申请站点'] }}</td>
          <td>{{ item['原属站点'] }}</td>
          <td>{{ item['当前保管点'] }}</td>
          <td>{{ item['查借单状态'] }}</td>
          <td>{{ item['仅有移库签收'] ? '是' : '否' }}</td>
          <td :data-testid="`track-conclusion-${item.loan_id}`">{{ item['本期结论'] }}</td>
          <td>{{ item['已确认采纳'] ? '是' : '否' }}</td>
        </tr>
        <tr v-if="!track.items.length">
          <td colspan="9" class="empty-state">该项目暂无关联样本查借单</td>
        </tr>
      </tbody>
    </table>
    <p v-if="track" class="status-legend">
      <span class="legend-item">本期采纳：{{ track.adopted.join('、') || '无' }}</span>
      <span class="legend-item">待补：{{ track.pending.join('、') || '无' }}</span>
      <span class="legend-item">已确认：{{ track.confirmed.join('、') || '无' }}</span>
    </p>

    <!-- 查借登记弹窗 -->
    <div v-if="loanForm.show" class="modal-backdrop" data-testid="loan-modal">
      <form class="modal" @submit.prevent="submitLoan">
        <h3>登记样本查借单</h3>
        <p class="page-desc">
          样本 {{ loanForm.sampleNo }}（记录 {{ loanForm.sampleId }}）现保管于
          {{ loanForm.station }}
        </p>
        <label class="create-field">
          <span>办理站点（当前保管点）</span>
          <input v-model="loanForm.station" data-testid="loan-station" readonly />
        </label>
        <label class="create-field">
          <span>申请人</span>
          <input v-model="loanForm.applicant" data-testid="loan-applicant" required />
        </label>
        <label class="create-field">
          <span>合作项目 ID</span>
          <input v-model.number="loanForm.projectId" data-testid="loan-project" type="number" required />
        </label>
        <label class="create-field">
          <span>备注说明</span>
          <input v-model="loanForm.remark" data-testid="loan-remark" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="loanForm.show = false">取消</button>
          <button class="btn primary" data-testid="loan-submit" type="submit">确认登记</button>
        </div>
      </form>
    </div>

    <!-- 移库登记弹窗 -->
    <div v-if="transferForm.show" class="modal-backdrop" data-testid="transfer-modal">
      <form class="modal" @submit.prevent="submitTransfer">
        <h3>登记实物移库单</h3>
        <p class="page-desc">
          样本 {{ transferForm.sampleNo }}（记录 {{ transferForm.sampleId }}）现保管于
          {{ transferForm.fromStation }}
        </p>
        <label class="create-field">
          <span>调出站点（当前保管点）</span>
          <input v-model="transferForm.fromStation" data-testid="transfer-from" readonly />
        </label>
        <label class="create-field">
          <span>调入站点</span>
          <input v-model="transferForm.toStation" data-testid="transfer-to" placeholder="如 丙站" required />
        </label>
        <label class="create-field">
          <span>调出站授权保管员</span>
          <input v-model="transferForm.custodian" data-testid="transfer-custodian" required />
        </label>
        <label class="create-field">
          <span>备注说明</span>
          <input v-model="transferForm.remark" data-testid="transfer-remark" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="transferForm.show = false">取消</button>
          <button class="btn primary" data-testid="transfer-submit" type="submit">确认登记</button>
        </div>
      </form>
    </div>

    <!-- 站点办理弹窗（受理/发放/签收） -->
    <div v-if="stationForm.show" class="modal-backdrop" data-testid="station-modal">
      <form class="modal" @submit.prevent="submitStationAction">
        <h3>{{ stationForm.title }}</h3>
        <label class="create-field">
          <span>办理站点</span>
          <input v-model="stationForm.station" data-testid="station-name" required />
        </label>
        <label class="create-field">
          <span>授权保管员</span>
          <input v-model="stationForm.custodian" data-testid="custodian-name" required />
        </label>
        <p class="page-desc">仅本单位授权保管员可确认交接（甲站-保管员甲 / 乙站-保管员乙 / 丙站-保管员丙）</p>
        <div class="page-actions">
          <button class="btn" type="button" @click="stationForm.show = false">取消</button>
          <button class="btn primary" data-testid="station-submit" type="submit">确认办理</button>
        </div>
      </form>
    </div>

    <!-- 档案回查弹窗 -->
    <div v-if="detail" class="modal-backdrop" data-testid="detail-modal" @click.self="detail = null">
      <div class="modal">
        <h3>样本档案回查（记录 {{ detail.sample.id }} · {{ detail.sample['样本编号'] }}）</h3>
        <p class="page-desc">
          归属站点：{{ detail.sample['归属站点'] }} ｜ 当前保管点：{{ detail.sample['当前保管点'] }}
          ｜ 实物状态：{{ detail.sample['实物状态'] }}
        </p>
        <table class="data-table">
          <thead>
            <tr><th>事件</th><th>站点</th><th>经办人</th><th>时间</th><th>备注</th></tr>
          </thead>
          <tbody>
            <tr v-for="(event, idx) in detail['保管轨迹']" :key="idx" :data-testid="`history-${idx}`">
              <td>{{ event['事件类型'] }}</td>
              <td>{{ event['站点'] }}</td>
              <td>{{ event['经办人'] }}</td>
              <td>{{ event['时间'] }}</td>
              <td>{{ event['备注'] }}</td>
            </tr>
          </tbody>
        </table>
        <div class="page-actions">
          <button class="btn primary" type="button" @click="detail = null">关闭</button>
        </div>
      </div>
    </div>

    <footer class="page-foot">
      <span>同编号样本分站点独立管理，历史签办人随保管轨迹永久保留</span>
      <span v-if="message" class="error-text">{{ message }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { onMounted, reactive, ref } from 'vue'

import {
  acceptSampleLoan,
  acceptSampleTransfer,
  createSampleLoan,
  createSampleTransfer,
  getResearchTrack,
  getSampleCirculationDetail,
  issueSampleLoan,
  listSampleLoans,
  listSampleTransfers,
  receiveSampleTransfer,
  runResearchTrack,
  searchAvailableSamples,
} from '@/api/backend-service'

type AnyRow = Record<string, any>

const available = ref<AnyRow[]>([])
const loans = ref<AnyRow[]>([])
const transfers = ref<AnyRow[]>([])
const track = ref<AnyRow | null>(null)
const detail = ref<AnyRow | null>(null)
const message = ref('')
const projectId = ref(4)
const query = reactive({ no: 'Q17', station: '' })

const loanForm = reactive({
  show: false,
  sampleId: 0,
  sampleNo: '',
  station: '',
  applicant: '',
  projectId: 4,
  remark: '',
})

const transferForm = reactive({
  show: false,
  sampleId: 0,
  sampleNo: '',
  fromStation: '',
  toStation: '',
  custodian: '',
  remark: '',
})

type StationKind = 'accept' | 'issue' | 'receive' | 'accept-transfer'
const stationForm = reactive({
  show: false,
  kind: 'accept' as StationKind,
  docId: 0,
  title: '',
  station: '',
  custodian: '',
})

function flash(error: unknown, fallback: string) {
  message.value = error instanceof Error ? error.message : fallback
}

async function loadAvailable() {
  try {
    const body = await searchAvailableSamples(query.no, query.station)
    available.value = body.items
  } catch (error) {
    flash(error, '可借阅样本检索失败')
  }
}

function resetSearch() {
  query.no = ''
  query.station = ''
  void loadAvailable()
}

async function loadLoans() {
  try {
    loans.value = (await listSampleLoans()).items
  } catch (error) {
    flash(error, '查借单加载失败')
  }
}

async function loadTransfers() {
  try {
    transfers.value = (await listSampleTransfers()).items
  } catch (error) {
    flash(error, '移库单加载失败')
  }
}

async function openDetail(sampleId: number) {
  try {
    detail.value = await getSampleCirculationDetail(sampleId)
  } catch (error) {
    flash(error, '样本档案回查失败')
  }
}

function openLoanForm(row: AnyRow) {
  loanForm.show = true
  loanForm.sampleId = Number(row.id)
  loanForm.sampleNo = row['样本编号']
  loanForm.station = row['当前保管点']
  loanForm.applicant = ''
  loanForm.projectId = projectId.value
  loanForm.remark = ''
}

async function submitLoan() {
  try {
    await createSampleLoan({
      sample_id: loanForm.sampleId,
      station: loanForm.station,
      applicant: loanForm.applicant,
      project_id: loanForm.projectId,
      remark: loanForm.remark,
    })
    loanForm.show = false
    message.value = '样本查借单已登记'
    await reloadAll()
  } catch (error) {
    flash(error, '查借单登记失败')
  }
}

function openTransferForm(row: AnyRow) {
  transferForm.show = true
  transferForm.sampleId = Number(row.id)
  transferForm.sampleNo = row['样本编号']
  transferForm.fromStation = row['当前保管点']
  transferForm.toStation = ''
  transferForm.custodian = ''
  transferForm.remark = ''
}

async function submitTransfer() {
  try {
    await createSampleTransfer({
      sample_id: transferForm.sampleId,
      from_station: transferForm.fromStation,
      to_station: transferForm.toStation,
      custodian: transferForm.custodian,
      remark: transferForm.remark,
    })
    transferForm.show = false
    message.value = '移库单已登记，可在移库单列表受理'
    await reloadAll()
  } catch (error) {
    flash(error, '移库单登记失败')
  }
}

function openStationForm(kind: StationKind, docId: number) {
  const titles: Record<StationKind, string> = {
    accept: '受理样本查借单',
    issue: '登记实际发放签字',
    receive: '调入站签收移库单',
    'accept-transfer': '调出站受理移库单',
  }
  stationForm.show = true
  stationForm.kind = kind
  stationForm.docId = docId
  stationForm.title = titles[kind]
  stationForm.station = ''
  stationForm.custodian = ''
}

async function submitStationAction() {
  try {
    if (stationForm.kind === 'accept') {
      await acceptSampleLoan(stationForm.docId, stationForm.station, stationForm.custodian)
    } else if (stationForm.kind === 'issue') {
      await issueSampleLoan(stationForm.docId, stationForm.station, stationForm.custodian)
    } else if (stationForm.kind === 'accept-transfer') {
      await acceptSampleTransfer(stationForm.docId, stationForm.station, stationForm.custodian)
    } else {
      await receiveSampleTransfer(stationForm.docId, stationForm.station, stationForm.custodian)
    }
    stationForm.show = false
    message.value = '办理完成'
    await reloadAll()
  } catch (error) {
    flash(error, '办理失败')
  }
}

async function loadTrack() {
  try {
    track.value = await getResearchTrack(projectId.value)
  } catch (error) {
    flash(error, '跟踪进度回查失败')
  }
}

async function runTrack() {
  try {
    track.value = await runResearchTrack(projectId.value)
    message.value = '跟踪进度已更新'
  } catch (error) {
    flash(error, '跟踪进度更新失败')
  }
}

async function reloadAll() {
  message.value = ''
  await Promise.all([loadAvailable(), loadLoans(), loadTransfers()])
}

onMounted(() => {
  void reloadAll()
  void loadTrack()
})
</script>

<style scoped>
.section-title {
  margin: 24px 0 10px;
  font-size: 16px;
  border-left: 4px solid #2f7d4f;
  padding-left: 8px;
}
</style>
