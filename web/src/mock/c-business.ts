// C사 비즈니스 리모컨. AMI 회의 ES2004a~d 를 한국어로 옮겨 줄였다.
// 뒤집히는 대목: 2차 '충전식 배터리 + 거치대' → 3차 공장 사정으로 '키네틱 배터리', 음성 인식은 '예산 안이면'
// → 4차 원가가 넘자 키네틱을 일반 건전지로 바꾸자는 말과, 음성 인식을 빼자는 말이 나온다.
// 역할: 강민지 PM, 서준호 산업 디자이너, 문가은 UI 디자이너, 장우진 마케팅.
import type { Project, ScriptLine } from '../data'
import { done, todo } from './people'

const PEOPLE = ['강민지', '서준호', '문가은', '장우진']
const DECISION = '키네틱 배터리를 쓰고 LCD 화면과 고무 버튼을 넣는다. 음성 인식은 예산 안에 들어오면 넣는다.'
const PRICE = '판매가는 25유로, 원가는 12.5유로를 넘지 않는다.'

export const C: Project = {
  name: 'C사 비즈니스 리모컨',
  plan: '팀 요금제',
  decision: DECISION,
  decidedAt: '11/25 개념 설계 회의, 공장에서 충전식 배터리를 쓸 수 없다고 알려 옴',
  exceptions: [],
  usedHours: 21,
  limitHours: 30,
  meetings: [
    {
      id: 'c4',
      date: '12/02 (수) 10:00',
      topic: '상세 설계와 최종 평가',
      status: 'planned',
      people: PEOPLE,
      agendas: [
        { title: '시제품 발표', subs: todo('음성으로 리모컨 찾기', '흑백 LCD 터치스크린', '로고 위치') },
        { title: '원가 점검', subs: todo('비싼 부품 찾기', '12.5유로 맞추기') },
        { title: '본사 건의', subs: todo('음성 인식 건의') },
        { title: '평가', subs: todo('제품 평가', '팀 진행 평가') },
      ],
      log: [],
      // shortcut: 데모에서는 회의 끝 정리를 서버(/end) 대신 이 목록으로 보여 준다. 근거는 ES2004d 실제 발언.
      tasks: [
        { title: '본사에 음성 인식 유지 건의', owner: '장우진', due: '12/04', evidence: '회의에서 모은 의견은 건의 사항으로 올리면 돼요' },
        { title: '최종 평가 설문 작성', owner: '강민지', due: '12/02', evidence: '회의 설문이랑 평가지가 남았어요' },
      ],
      minutes: 0,
    },
    {
      id: 'c3',
      date: '11/25 (수) 10:00',
      topic: '개념 설계',
      status: 'done',
      people: PEOPLE,
      agendas: [
        { title: '트렌드 조사', subs: done('말랑한 촉감', '과일과 채소 색') },
        { title: '부품 발표', subs: done('키네틱 배터리', '고무와 플라스틱') },
        { title: 'UI 발표', subs: done('자주 쓰는 버튼', 'LCD 그래픽 화면', '음성 인식') },
      ],
      log: [
        { kind: 'conflict', text: '우리가 정한 건 키네틱 충전에 손목시계형 건전지예요', outcome: '변경', reason: '공장에서 충전식 배터리를 쓸 수 없다고 알려 옴', agenda: 1 },
        { kind: 'clarify', text: '예산상 음성 인식이 안 되면 호루라기 소리로 찾는 방법도 있어요', outcome: '범위: 예산 확인 후', reason: '', agenda: 2 },
      ],
      tasks: [],
      summary:
        '지난 결정을 다시 짚은 뒤, 마케팅이 사용자 요구와 패션 트렌드를 발표했습니다. 산업 디자이너는 공장 사정으로 이미 이야기한 기능 몇 개를 쓸 수 없다고 알리고, 충전식 배터리 대신 키네틱 배터리와 고무와 플라스틱 재질을 제안했습니다. 팀은 LCD 화면, 고무 버튼, 과일 색의 바꿔 끼우는 고무 커버, 키네틱 배터리로 정했고, 음성 인식은 너무 비싸지 않으면 넣기로 했습니다.',
      minutes: 38,
    },
    {
      id: 'c2',
      date: '11/24 (화) 10:00',
      topic: '기능 설계',
      status: 'done',
      people: PEOPLE,
      agendas: [
        { title: '부품 발표', subs: done('기본 부품', '작은 배터리') },
        { title: 'UI 발표', subs: done('복잡한 기능 숨기기') },
        { title: '마케팅 발표', subs: done('사용자 요구 조사', '대상 고객') },
        { title: '새 요구 사항', subs: done('텔레텍스트 빼기', 'TV 전용', '회사 이미지') },
      ],
      log: [
        { kind: 'extra', text: '중간대 비즈니스 계층을 겨냥하는 게 좋겠어요', outcome: '등록', reason: '', agenda: 2 },
        { kind: 'extra', text: '충전식으로, 거치대에서 충전하게 하죠', outcome: '등록', reason: '', agenda: 0 },
      ],
      tasks: [{ title: '설명서에 대한 소비자 의견 조사', owner: '장우진', due: '11/25', evidence: '다음 회의 전에 마케팅이 특별히 볼 게 있을까요?' }],
      summary:
        '산업 디자이너가 리모컨의 기본 부품을 설명하고 더 작은 배터리를 제안했습니다. UI 디자이너는 복잡한 기능을 안쪽에 숨기는 단순한 설계를, 마케팅은 쉬운 화면과 앞선 기술을 함께 원하는 사용자 조사 결과를 발표했습니다. 팀은 디자인 하나만 만들고, 젊은 비즈니스 계층을 겨냥하며, 조개껍데기 모양에 LCD 화면, 충전 거치대, 쉬운 설명서, 여러 가지 커버를 넣기로 했습니다.',
      minutes: 39,
    },
    {
      id: 'c1',
      date: '11/23 (월) 10:00',
      topic: '킥오프',
      status: 'done',
      people: PEOPLE,
      agendas: [
        { title: '프로젝트 목표', subs: done('유행하면서 쓰기 쉬운 리모컨') },
        { title: '소개와 그리기 연습', subs: done('자기소개', '화이트보드 그리기') },
        { title: '예산과 판매가', subs: done('판매가', '목표 이익') },
        { title: '리모컨 사용 경험', subs: done('메뉴로 기능 묶기', 'LCD 화면') },
      ],
      log: [],
      tasks: [{ title: '다음 회의 발표 준비', owner: '강민지', due: '11/24', evidence: '저는 또 멋진 파워포인트 발표를 하게 됐네요' }],
      summary:
        'PM이 유행을 따르면서도 쓰기 쉬운 리모컨을 만든다는 목표와 전체 일정을 소개했습니다. 팀원들이 서로 인사하고 화이트보드에 그림을 그려 보았습니다. 예산과 판매가, 목표 이익을 확인한 뒤, 기능을 메뉴로 묶는 방법과 LCD 화면을 넣는 아이디어를 이야기했습니다. 예산이 모든 기능을 담기에는 모자랄 수 있습니다.',
      minutes: 20,
    },
  ],
}

// 12/02 상세 설계 회의의 예시 발언. ES2004d 실제 발언 순서.
export const C_SCRIPT: ScriptLine[] = [
  { speaker: '서준호', text: '음성 인식은 넣었어요. 메일에 구하기 쉽다고 해서 싸겠다고 봤거든요' },
  { speaker: '서준호', text: '"리모컨 어디 있어?" 하고 부르면 "여기 있어요" 하고 대답하는 식이죠', done: [0, 0] },
  { speaker: '서준호', text: '위쪽 화면은 말씀드린 대로 안으로 쏙 들어간 흑백 LCD 터치스크린이에요', done: [0, 1] },
  { speaker: '강민지', text: '그러면 가장 비싼 건 전자 부품이랑 인터페이스네요', done: [1, 0] },
  {
    speaker: '장우진',
    text: '우리가 아끼던 키네틱 배터리를 포기하고 일반 건전지로 가면 크게 달라질까요',
    card: { kind: 'conflict', prior: DECISION, say: '잠깐만요. 지난 회의에서 키네틱 배터리를 쓰기로 했습니다. 일반 건전지로 바꾸는 건가요?' },
  },
  { speaker: '문가은', text: '고객들은 배터리 얘기는 한 번도 안 했어요. 배터리는 아무도 안 들여다봐요' },
  {
    speaker: '서준호',
    text: '말하기 싫지만, 음성 인식을 빼면 맞출 수 있어요',
    card: { kind: 'clarify', prior: DECISION, say: '음성 인식을 어디까지 빼는 이야기인가요?', choices: ['정식 적용', '시제품만', '나중에 정함'] },
  },
  { speaker: '서준호', text: '그걸 빼면 12.35유로가 돼요', done: [1, 1] },
  {
    speaker: '강민지',
    text: '음성 인식은 비즈니스용 고급형에만 넣는 방법도 있어요. 고를 수 있게요',
    card: { kind: 'extra', say: '안건에 없는 주제입니다. 고급형을 따로 내는 방안을 추가 논의 사항으로 적어 둘까요?' },
  },
  {
    speaker: '서준호',
    text: '더 좋은 제품이면 돈을 더 낸다고 했는데, 왜 꼭 25유로에 팔아야 하는지 모르겠어요',
    card: { kind: 'conflict', prior: PRICE, say: '잠깐만요. 킥오프 회의에서 판매가는 25유로로 정했습니다. 판매가를 바꾸는 건가요?' },
  },
  { speaker: '장우진', text: '본사 기준에 맞춰 만들고, 회의에서 모은 의견은 건의 사항으로 올리죠', done: [2, 0] },
]
