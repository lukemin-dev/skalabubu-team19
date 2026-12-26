import { Badge } from '@astryxdesign/core/Badge'
import { Banner } from '@astryxdesign/core/Banner'
import { Card } from '@astryxdesign/core/Card'
import { Grid } from '@astryxdesign/core/Grid'
import { Heading } from '@astryxdesign/core/Heading'
import { HStack } from '@astryxdesign/core/HStack'
import { MetadataList, MetadataListItem } from '@astryxdesign/core/MetadataList'
import { NumberInput } from '@astryxdesign/core/NumberInput'
import { ProgressBar } from '@astryxdesign/core/ProgressBar'
import { RadioList, RadioListItem } from '@astryxdesign/core/RadioList'
import { Switch } from '@astryxdesign/core/Switch'
import { Table } from '@astryxdesign/core/Table'
import { Text } from '@astryxdesign/core/Text'
import { VStack } from '@astryxdesign/core/VStack'
import { useEffect, useState } from 'react'
import type { Ctx } from '../App'
import { call } from '../data'

// 제공사 PM 화면: 요금제 설계와 분석. 계산은 전부 /meeting/api/pricing/* 가 한다(이 화면은 식을 갖지 않는다).
// 모양은 Astryx 의 본보기에서 가져왔다: 폼 옆 요약이 다시 계산되는 Checkout Form, 숫자 타일과 달성 막대의
// Executive Summary Dashboard, 후보를 나란히 놓는 Comparison Table. 요금제 목록은 Astryx 의 가격 블록
// 'RadioList - Pricing Tier'(이름 옆에 가격이 붙는 선택 목록) 그대로다.
// 아래 두 상수의 이름은 주소가 받는 이름과 같아야 한다(tests/test_admin_page.py 가 본다).
const NEED = { hours: 12, ledgers: 2, voice: true }
const PLAN = { teams: 2, price: 59000, limit_hours: 30, demand_hours: 30, text_per_day: 0, fx: 1400 }
const LIMITS = [10, 20, 30, 40]

type PlanId = 'free' | 'team' | 'quote'
type Pick = { recommended_plan: PlanId; monthly_price: number | null; remaining_hours: number | null }
type Sim = { revenue: number; cost: number; margin: number; shortfall_hours: number; recommended_plan: PlanId; cost_per_minute: number }

const PLAN_NAME: Record<PlanId, string> = { free: '무료', team: '팀', quote: '회사' }
const won = (n: number) => n.toLocaleString('ko-KR') + '원'
const hrs = (n: number) => (Math.round(n * 10) / 10).toLocaleString('ko-KR') + '시간'

export default function Pricing(_: { ctx: Ctx }) {
  const [need, setNeed] = useState(NEED)
  const [plan, setPlan] = useState(PLAN)
  const [pick, setPick] = useState<Pick>()
  const [now, setNow] = useState<Sim>()
  const [rows, setRows] = useState<(Sim & { limit: number })[]>([])
  const [error, setError] = useState('')
  const [chosen, setChosen] = useState<PlanId>() // 목록에서 직접 고른 요금제. 조건을 바꾸면 다시 추천을 따른다.

  // 고객 조건이나 팀 요금제(가격 · 한도)가 바뀌면 추천을 다시 받는다.
  useEffect(() => {
    let fresh = true
    call<Pick>('/pricing/recommend', { ...need, limit_hours: plan.limit_hours, price: plan.price })
      .then((r) => fresh && setPick(r))
      .catch((e: Error) => fresh && setError(e.message))
    return () => {
      fresh = false
    }
  }, [need, plan.limit_hours, plan.price])

  // 손익: 지금 한도 한 번 + 한도만 바꾼 네 번. 늦게 온 답이 새 답을 덮지 않게 한다.
  useEffect(() => {
    let fresh = true
    Promise.all([plan.limit_hours, ...LIMITS].map((limit) => call<Sim>('/pricing/simulate', { ...plan, limit_hours: limit })))
      .then(([head, ...rest]) => {
        if (!fresh) return
        setError('')
        setNow(head)
        setRows(rest.map((r, i) => ({ ...r, limit: LIMITS[i] })))
      })
      .catch((e: Error) => fresh && setError(e.message))
    return () => {
      fresh = false
    }
  }, [plan])

  const set = (key: keyof typeof PLAN) => (value: number) => setPlan((p) => ({ ...p, [key]: value }))
  const picked = pick?.recommended_plan
  const need1 = (patch: Partial<typeof NEED>) => {
    setChosen(undefined)
    setNeed((n) => ({ ...n, ...patch }))
  }
  const share = !now ? 0 : now.revenue > 0 ? Math.min(100, Math.round((now.cost / now.revenue) * 100)) : now.cost > 0 ? 100 : 0
  const loss = !!now && now.margin < 0

  const plans: { id: PlanId; price: string; per: string; hours: string; ledgers: string; ai: string; who: string; note?: string }[] = [
    { id: 'free', price: '0원', per: '월', hours: '월 3시간', ledgers: '1개', ai: '카드(글)만', who: '처음 써 보는 작은 팀' },
    { id: 'team', price: won(plan.price), per: '월', hours: `월 ${hrs(plan.limit_hours)}`, ledgers: '5개', ai: '목소리 + 카드', who: '매주 회의하는 프로젝트 팀' },
    { id: 'quote', price: '견적', per: '계약', hours: '월 300시간(가정)', ledgers: '계약 수량', ai: '목소리 + 권한별 검색', who: '여러 팀이 함께 쓰는 회사', note: '설계만 한 요금제입니다. 결제는 아직 없습니다.' },
  ]

  const shown = plans.find((p) => p.id === (chosen ?? picked)) ?? plans[1]

  return (
    <div className="wrap pricing">
      <header className="head">
        <div>
          <h1>요금제 설계와 분석</h1>
          <p>제공사 PM · 요금은 회의 시간으로 받습니다. 가격과 한도를 바꾸면 권할 요금제와 한 달 손익이 다시 계산됩니다.</p>
        </div>
      </header>

      {error && <Banner status="error" title="계산하지 못했습니다" description={error} />}

      <section className="sec">
        <h2>요금제 3가지 · 한 달 회의 시간, 장부 수, AI가 끼어드는 방식으로 나눕니다</h2>
        <Grid columns={{ minWidth: 220, max: 2 }} gap={3} align="start">
          <Card>
            <RadioList label="요금제" description="하나를 고르면 자세히 나옵니다. 아래 조건을 바꾸면 맞는 요금제가 다시 골라집니다." value={shown.id} onChange={(id) => setChosen(id as PlanId)}>
              {plans.map((p) => (
                <RadioListItem
                  key={p.id}
                  value={p.id}
                  aria-label={`${PLAN_NAME[p.id]} 요금제, ${p.price}`}
                  label={
                    <HStack gap={2} vAlign="center">
                      <Text weight="semibold">{PLAN_NAME[p.id]}</Text>
                      {picked === p.id && <Badge variant="purple" label="이 조건에 추천" />}
                    </HStack>
                  }
                  description={p.who}
                  endContent={
                    <Text type="body" color="secondary" hasTabularNumbers>
                      {p.price} / {p.per}
                    </Text>
                  }
                />
              ))}
            </RadioList>
          </Card>
          <Card variant={picked === shown.id ? 'purple' : 'default'}>
            <VStack gap={3}>
              <Heading level={3}>{PLAN_NAME[shown.id]} 요금제</Heading>
              <Text size="3xl" weight="bold" hasTabularNumbers>
                {shown.price}
                <Text type="supporting" color="secondary"> / {shown.per}</Text>
              </Text>
              <MetadataList>
                <MetadataListItem label="회의 시간">{shown.hours}</MetadataListItem>
                <MetadataListItem label="장부">{shown.ledgers}</MetadataListItem>
                <MetadataListItem label="AI 개입">{shown.ai}</MetadataListItem>
              </MetadataList>
              {shown.note && <Text type="supporting" color="secondary">{shown.note}</Text>}
            </VStack>
          </Card>
        </Grid>
      </section>

      <Grid columns={{ minWidth: 220, max: 2 }} gap={3} align="start">
        <Card>
          <VStack gap={4}>
            <VStack gap={1}>
              <Text type="supporting" color="secondary">고객 쪽에서 보면</Text>
              <Heading level={2}>이 팀에는 어떤 요금제?</Heading>
            </VStack>
            <NumberInput label="한 달 회의 시간" units="시간" min={0} step={1} hasNumberSteppers value={need.hours} onChange={(hours) => need1({ hours })} />
            <NumberInput label="장부(프로젝트) 수" units="개" min={1} isIntegerOnly hasNumberSteppers value={need.ledgers} onChange={(ledgers) => need1({ ledgers })} />
            <Switch label="목소리 개입 사용" description="끄면 AI가 글 카드로만 알립니다." value={need.voice} onChange={(voice) => need1({ voice })} />
            <Card variant="muted" padding={3}>
              <VStack gap={1}>
                <Text size="xl" weight="bold">{pick ? `${PLAN_NAME[pick.recommended_plan]} 요금제` : '계산 중'}</Text>
                <Text type="supporting" color="secondary">
                  {!pick
                    ? ''
                    : pick.monthly_price === null || pick.remaining_hours === null
                      ? '정해진 가격의 요금제로는 모자랍니다. 회사형 견적이 필요합니다.'
                      : `월 ${won(pick.monthly_price)} · 한도까지 ${hrs(pick.remaining_hours)} 남음`}
                </Text>
              </VStack>
            </Card>
          </VStack>
        </Card>

        <Card>
          <VStack gap={4}>
            <VStack gap={1}>
              <Text type="supporting" color="secondary">우리 쪽에서 보면</Text>
              <Heading level={2}>팀 요금제의 한 달 손익</Heading>
            </VStack>
            <Grid columns={{ minWidth: 150, max: 3 }} gap={3}>
              <NumberInput label="가입한 팀 수" units="곳" min={0} isIntegerOnly hasNumberSteppers value={plan.teams} onChange={set('teams')} />
              <NumberInput label="월 가격" units="원" min={0} step={1000} isIntegerOnly hasNumberSteppers value={plan.price} onChange={set('price')} />
              <NumberInput label="팀당 한도" units="시간" min={0} hasNumberSteppers value={plan.limit_hours} onChange={set('limit_hours')} />
              <NumberInput label="팀당 실제 사용" units="시간" min={0} hasNumberSteppers value={plan.demand_hours} onChange={set('demand_hours')} />
              <NumberInput label="하루 글 입력" units="건" min={0} isIntegerOnly hasNumberSteppers value={plan.text_per_day} onChange={set('text_per_day')} />
              <NumberInput label="환율" units="원/달러" min={1} step={50} hasNumberSteppers value={plan.fx} onChange={set('fx')} />
            </Grid>
            <Grid columns={2} gap={2}>
              {(
                [
                  ['월 매출', now && won(now.revenue)],
                  ['변동원가', now && won(now.cost)],
                  ['기여이익', now && won(now.margin)],
                  ['회의 1분 원가', now && now.cost_per_minute.toLocaleString('ko-KR') + '원'],
                ] as const
              ).map(([label, value]) => (
                <Card key={label} variant="muted" padding={3}>
                  <VStack gap={0.5}>
                    <Text type="supporting" color="secondary">{label}</Text>
                    <HStack gap={2} vAlign="center">
                      <Text size="xl" weight="bold" hasTabularNumbers>{value ?? '–'}</Text>
                      {label === '기여이익' && loss && <Badge variant="error" label="손해" />}
                    </HStack>
                  </VStack>
                </Card>
              ))}
            </Grid>
            <ProgressBar label="매출에서 원가가 차지하는 몫" value={share} hasValueLabel variant={loss ? 'error' : share >= 80 ? 'warning' : 'accent'} />
            {loss && <Banner status="error" title="원가가 매출보다 큽니다" description="가격을 올리거나 한도를 줄여야 합니다." />}
            {!loss && !!now && now.shortfall_hours > 0 && (
              <Banner status="warning" title={`팀마다 ${hrs(now.shortfall_hours)}이 모자랍니다`} description="한도를 넘는 시간은 직접 입력으로 바뀝니다. 이 사용량이면 회사형 견적을 권합니다." />
            )}
          </VStack>
        </Card>
      </Grid>

      <section className="sec">
        <h2>한도를 바꾸면 · 팀 수, 가격, 사용 시간, 환율은 그대로 두고 한도만 바꾼 결과</h2>
        <div className="scroll-x">
        <Table
          data={rows}
          idKey="limit"
          hasHover
          columns={[
            {
              key: 'limit',
              header: '팀당 한도',
              renderCell: (r) => (
                <HStack gap={2} vAlign="center">
                  <Text weight="semibold" hasTabularNumbers>{hrs(r.limit)}</Text>
                  {r.limit === plan.limit_hours && <Badge variant="purple" label="지금" />}
                </HStack>
              ),
            },
            { key: 'shortfall_hours', header: '모자란 시간', align: 'end', renderCell: (r) => (r.shortfall_hours > 0 ? hrs(r.shortfall_hours) : '없음') },
            { key: 'cost', header: '변동원가', align: 'end', renderCell: (r) => won(r.cost) },
            { key: 'margin', header: '기여이익', align: 'end', renderCell: (r) => won(r.margin) },
            {
              key: 'recommended_plan',
              header: '이 사용량이면',
              align: 'end',
              renderCell: (r) => <Badge variant={r.recommended_plan === 'team' ? 'success' : 'warning'} label={r.recommended_plan === 'team' ? '팀 요금제로 충분' : '회사형 견적'} />,
            },
          ]}
        />
        </div>
        <VStack gap={1}>
          <Text type="supporting" color="secondary">변동원가는 쓴 만큼 나가는 AI 사용료입니다. 받아쓰기(1분 0.0045달러)와 판정(한 문장 약 0.0019달러)을 더한 값이고, 판정 비용은 시험 문장 41개로 쟀습니다.</Text>
          <Text type="supporting" color="secondary">1분에 5문장을 판정한다는 것은 가정입니다. 실제 회의에서 재지 못했습니다. 목소리 합성 비용은 들어 있지 않습니다.</Text>
          <Text type="supporting" color="secondary">모의 계산입니다. 고객의 실제 사용량이나 결제에는 쓰지 않습니다.</Text>
        </VStack>
      </section>
    </div>
  )
}
