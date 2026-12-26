// A사 TV 리모컨 신제품. AMI 회의 ES2002a~d 를 한국어로 옮겨 줄였다.
// 회의 4번: 킥오프 → 기능 설계 → 개념 설계 → 상세 설계(시연용, 예정).
// 뒤집히는 대목: 2차 '일반 건전지' → 3차 '키네틱 배터리' → 4차 원가 때문에 키네틱·고무 버튼을 뺀다.
// 역할: 박서연 PM, 김도윤 산업 디자이너, 이하늘 UI 디자이너, 정민재 마케팅.
import type { Project, ScriptLine } from '../data'
import { done, todo } from './people'

const PEOPLE = ['박서연', '김도윤', '이하늘', '정민재']
const DECISION = '키네틱(흔들어 충전) 배터리와 고무 버튼을 쓰고, LCD 화면은 넣지 않는다.'

export const A: Project = {
  name: 'A사 TV 리모컨 신제품',
  plan: '팀 요금제',
  decision: DECISION,
  decidedAt: '11/20 개념 설계 회의, 트렌드 조사: 새롭고 과일처럼 말랑한 느낌',
  exceptions: [],
  usedHours: 12,
  limitHours: 30,
  meetings: [
    {
      id: 'a4',
      date: '12/01 (화) 14:00',
      topic: '상세 설계와 원가 맞추기',
      status: 'planned',
      people: PEOPLE,
      agendas: [
        { title: '지난 회의 정리', subs: todo('지난 결정 다시 보기') },
        { title: '시제품 발표', subs: todo('눈사람 모양 시제품', 'LCD와 스크롤 휠') },
        { title: '원가 점검 (12.5유로 이하)', subs: todo('전원', '케이스 곡면', '버튼 재질과 색', 'LCD와 칩') },
        { title: '평가', subs: todo('시제품 평가', '진행 과정 평가') },
      ],
      log: [],
      // shortcut: 데모에서는 회의 끝 정리를 서버(/end) 대신 이 목록으로 보여 준다. 근거는 ES2002d 실제 발언.
      tasks: [
        { title: '원가표의 버튼 수를 4개로 잡아 다시 계산', owner: '김도윤', due: '12/02', evidence: '안전하게 버튼은 네 개로 잡아 둘게요' },
        { title: 'LCD 패널과 고급 칩을 뺀 수정 시제품', owner: '김도윤', due: '12/03', evidence: 'LCD 패널이랑 고급 칩을 같이 빼면 돼요' },
        { title: '로고 양각 비용 확인', owner: '정민재', due: '12/03', evidence: '로고를 양각으로 넣으면 그것도 돈이 들지 않아요?' },
      ],
      minutes: 0,
    },
    {
      id: 'a3',
      date: '11/20 (금) 10:00',
      topic: '개념 설계',
      status: 'done',
      people: PEOPLE,
      agendas: [
        { title: '트렌드 조사 발표', subs: done('과일과 채소 느낌', '말랑한 촉감') },
        { title: '재료, 부품, 배터리', subs: done('배터리 종류', 'LCD 화면 여부', '조그 다이얼') },
        { title: '모양과 색', subs: done('눈사람 모양', '회사 색') },
      ],
      log: [
        { kind: 'conflict', text: '키네틱 쪽이 저는 제일 재미있어요. 자동 손목시계처럼 흔들기만 하면 되니까요', outcome: '변경', reason: '새로운 느낌을 주고, 건전지는 예비로 둔다', agenda: 1 },
        { kind: 'extra', text: '그럼 LCD 화면은 필요 없는 거죠?', outcome: '등록', reason: '리모컨이 사용자에게 말을 걸 필요는 없다', agenda: 1 },
        { kind: 'extra', text: '버튼은 고무로 가는 거고요', outcome: '등록', reason: '과일처럼 말랑한 촉감', agenda: 2 },
      ],
      tasks: [
        { title: '점토로 시제품 만들기', owner: '김도윤', due: '12/01', evidence: '디자이너 두 분은 점토로 시제품 작업을 하실 거예요' },
        { title: '점토로 시제품 만들기', owner: '이하늘', due: '12/01', evidence: '디자이너 두 분은 점토로 시제품 작업을 하실 거예요' },
      ],
      summary:
        '지난 회의 결정을 다시 짚은 뒤, 마케팅이 트렌드 조사 결과로 "멋있고, 기술적으로 새롭고, 쓰기 쉽고, 과일과 채소 느낌이 나는 제품"이 필요하다고 발표했습니다. 산업 디자이너가 재료, 부품, 배터리 선택지를 설명했고, 팀은 눈사람 모양의 곡선형 리모컨에 플라스틱과 고무 재질, 키네틱 배터리, 고무 버튼, 조그 다이얼을 쓰기로 했습니다. 말대꾸 기능과 LCD 화면은 넣지 않습니다.',
      minutes: 40,
    },
    {
      id: 'a2',
      date: '11/18 (수) 10:00',
      topic: '기능 설계',
      status: 'done',
      people: PEOPLE,
      agendas: [
        { title: '새 요구 사항', subs: done('텔레텍스트 빼기', 'TV 전용') },
        { title: 'UI 발표: 기존 제품의 문제', subs: done('기존 리모컨 2종 비교') },
        { title: '마케팅 발표: 사용자 요구', subs: done('대상 연령', '음성 인식 여부') },
        { title: '산업 디자인 발표: 내부 구조', subs: done('적외선 센서', '전원') },
      ],
      log: [
        { kind: 'extra', text: '15~35세를 겨냥하는 걸로 다들 괜찮으세요?', outcome: '등록', reason: '', agenda: 2 },
        { kind: 'extra', text: '그럼 그냥 일반 건전지로 가죠', outcome: '등록', reason: '충전식은 굳이 신경 쓸 필요가 없다', agenda: 3 },
      ],
      tasks: [
        { title: '부품 콘셉트', owner: '김도윤', due: '11/20', evidence: '산업 디자이너는 부품 콘셉트를 생각해 주세요' },
        { title: '사용자 인터페이스 설계', owner: '이하늘', due: '11/20', evidence: 'UI 디자이너는 사용자 인터페이스를 생각해 주세요' },
        { title: '트렌드 조사', owner: '정민재', due: '11/20', evidence: '마케팅은 트렌드 조사를 맡아 주세요' },
      ],
      summary:
        'PM이 새 요구 사항(텔레텍스트 제외, TV 전용, 회사 색과 디자인 반영)을 알렸습니다. UI 디자이너가 기존 리모컨 두 개의 문제를 짚었고, 마케팅이 사용자 요구를 발표했습니다. 팀은 버튼을 전원, 채널, 음량, 숫자로 줄이고, 15~35세를 대상으로, 적외선 센서와 일반 건전지를 쓰기로 했습니다. 기능을 어떻게 묶을지와 음성 인식을 넣을지는 남은 문제입니다.',
      minutes: 36,
    },
    {
      id: 'a1',
      date: '11/16 (월) 10:00',
      topic: '킥오프',
      status: 'done',
      people: PEOPLE,
      agendas: [
        { title: '참석자 소개', subs: done('역할 소개') },
        { title: '그림 그리기 연습', subs: done('좋아하는 동물 그리기') },
        { title: '프로젝트 예산', subs: done('판매가', '원가 상한') },
        { title: '리모컨 기능 이야기', subs: done('TV 전용 여부') },
      ],
      log: [
        { kind: 'extra', text: '설명서대로라면 이 리모컨을 25유로에 팔고, 목표는 5천만 유로예요', outcome: '등록', reason: '', agenda: 2 },
        { kind: 'extra', text: '원가는 판매가의 절반인 12.5유로를 넘으면 안 돼요', outcome: '등록', reason: '', agenda: 2 },
      ],
      tasks: [
        { title: '실제 작동 설계', owner: '김도윤', due: '11/18', evidence: '산업 디자이너는 실제 작동 설계를 맡아 주세요' },
        { title: '리모컨이 채워야 할 요구 사항 정리', owner: '정민재', due: '11/18', evidence: '리모컨이 어떤 요구 사항을 채워야 하는지 생각해 주세요' },
      ],
      summary:
        'PM이 프로젝트를 소개하고, 팀원들이 좋아하는 동물을 그리며 서로 인사했습니다. 판매가는 25유로, 원가는 12.5유로 이하, 국제 시장에 판매하기로 했습니다. TV 전용으로 할지는 아직 정하지 못했습니다.',
      minutes: 18,
    },
  ],
}

// 12/01 상세 설계 회의에서 '예시 발언'을 누를 때마다 순서대로 나오는 말. ES2002d 실제 발언 순서.
export const A_SCRIPT: ScriptLine[] = [
  { speaker: '박서연', text: '지난번 정리부터 할게요. 눈사람 모양 리모컨에 LCD 화면은 없고, 말대꾸 기능도 없고요', done: [0, 0] },
  { speaker: '박서연', text: '전원은 키네틱이랑 건전지를 같이 쓰고, 버튼은 고무로 하기로 했었죠' },
  { speaker: '이하늘', text: '원가표를 보니까 안에 버튼을 많이 넣는 게 꽤 비싸게 나왔어요', done: [1, 0] },
  {
    speaker: '이하늘',
    text: '그래서 대신 아주 작은 기본 LCD 화면을 넣고, 스크롤 휠로 메뉴에 들어가게 했어요',
    done: [1, 1],
    card: { kind: 'clarify', prior: DECISION, say: '지난 회의에서 LCD 화면은 넣지 않기로 했습니다. 어디까지 적용하는 이야기인가요?', choices: ['정식 적용', '시제품만', '나중에 정함'] },
  },
  {
    speaker: '박서연',
    text: '전원 쪽은 건전지만 있네요. 키네틱은 원가 때문에 빠진 거죠',
    done: [2, 0],
    card: { kind: 'conflict', prior: DECISION, say: '잠깐만요. 지난 회의에서 키네틱 배터리를 쓰기로 했습니다. 원가 때문에 빼는 건가요?' },
  },
  { speaker: '박서연', text: '케이스는 양쪽으로 둥근 이중 곡면으로 하는 거죠', done: [2, 1] },
  {
    speaker: '김도윤',
    text: '고무는 빼야 할 것 같아요',
    card: { kind: 'conflict', prior: DECISION, say: '지난 회의에서 버튼은 고무로 하기로 했습니다. 고무 버튼을 빼는 건가요?' },
  },
  { speaker: '박서연', text: '지금 16.8유로라 꽤 넘었어요. 뭔가 하나는 빼야 해요' },
  { speaker: '김도윤', text: 'LCD 패널이랑 고급 칩을 같이 빼면 돼요. 사용자는 TV 화면을 보면서 누르면 되니까요', done: [2, 3] },
  { speaker: '김도윤', text: '그럼 버튼은 그냥 기본 색으로 하면 원가가 좀 줄어요', done: [2, 2] },
  { speaker: '박서연', text: '이제 예산 안으로 들어왔어요. 0.5유로 여유도 있고요' },
  {
    speaker: '정민재',
    text: '로고를 양각으로 넣으면 그것도 돈이 들지 않아요?',
    card: { kind: 'extra', say: '안건에 없는 주제입니다. 로고 양각 비용을 추가 논의 사항으로 적어 둘까요?' },
  },
]
