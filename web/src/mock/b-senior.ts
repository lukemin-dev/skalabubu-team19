// B사 시니어 리모컨. AMI 회의 TS3003a~d 를 한국어로 옮겨 줄였다.
// 뒤집히는 대목: 2차에 '주 사용자 60~80세, 거치대 포함'으로 정했는데,
// 4차에서 원가 때문에 거치대를 빼고, 스크롤 휠을 넣으면서 대상을 젊은 층으로 바꾸자는 말이 나온다.
// 역할: 최유진 PM, 한지호 산업 디자이너, 오세린 UI 디자이너, 윤태오 마케팅.
import type { Project, ScriptLine } from '../data'
import { done, todo } from './people'

const PEOPLE = ['최유진', '한지호', '오세린', '윤태오']
const DECISION = '주 사용자는 60~80세 어르신이고, 버튼은 적게 두며, 충전 거치대를 함께 준다.'

export const B: Project = {
  name: 'B사 시니어 리모컨',
  plan: '무료 요금제',
  decision: DECISION,
  decidedAt: '11/17 기능 설계 회의, 어르신용 리모컨을 따로 내놓자는 제안',
  exceptions: [],
  usedHours: 2,
  limitHours: 3,
  meetings: [
    {
      id: 'b4',
      date: '12/01 (화) 16:00',
      topic: '상세 설계',
      status: 'planned',
      people: PEOPLE,
      agendas: [
        { title: '시제품 발표', subs: todo('버튼과 스크롤 휠', 'LCD 도움말') },
        { title: '원가 점검', subs: todo('충전 거치대', '판매 목표') },
        { title: '대상 고객', subs: todo('대상 연령 다시 보기') },
      ],
      log: [],
      // shortcut: 데모에서는 회의 끝 정리를 서버(/end) 대신 이 목록으로 보여 준다. 근거는 TS3003d 실제 발언.
      tasks: [
        { title: '최종 발표 자료 만들기', owner: '최유진', due: '12/01', evidence: '이제 최종 발표를 만들게요' },
        { title: '평가 설문 작성', owner: '오세린', due: '12/01', evidence: '설문을 하나 더 채워야 할 것 같아요' },
      ],
      minutes: 0,
    },
    {
      id: 'b3',
      date: '11/24 (화) 10:00',
      topic: '개념 설계',
      status: 'done',
      people: PEOPLE,
      agendas: [
        { title: '트렌드 조사', subs: done('어두운 색', '나무 같은 친숙한 재질') },
        { title: '부품 선택', subs: done('배터리와 거치대', '칩', 'LCD 또는 음성 인식') },
        { title: '케이스', subs: done('바꿔 끼우는 커버', '한쪽 곡면') },
      ],
      log: [],
      tasks: [
        { title: '겉모양(룩앤필) 디자인 함께 작업', owner: '한지호', due: '12/01', evidence: '이번엔 산업 디자이너와 UI 디자이너가 같이 작업해 주세요' },
        { title: '겉모양(룩앤필) 디자인 함께 작업', owner: '오세린', due: '12/01', evidence: '이번엔 산업 디자이너와 UI 디자이너가 같이 작업해 주세요' },
      ],
      summary:
        '지난 결정을 다시 짚은 뒤, 마케팅이 트렌드 조사 결과로 멋있고 새롭고 쓰기 쉬우며, 어두운 색과 알아보기 쉬운 모양, 나무처럼 친숙한 재질이 필요하다고 발표했습니다. 팀은 충전 거치대에서 충전되는 일반 배터리, 고급 칩, 나무나 플라스틱으로 된 바꿔 끼우는 커버, 한쪽 곡면 케이스로 정했습니다. LCD 화면과 음성 인식 중 무엇을 넣을지는 남은 문제입니다.',
      minutes: 38,
    },
    {
      id: 'b2',
      date: '11/17 (화) 14:00',
      topic: '기능 설계',
      status: 'done',
      people: PEOPLE,
      agendas: [
        { title: '마케팅 발표', subs: done('사용자 요구', '대상 고객', '잃어버림 방지') },
        { title: 'UI 발표', subs: done('큰 버튼', '화면') },
        { title: '산업 디자인 발표', subs: done('내부 구조') },
        { title: '새 요구 사항', subs: done('텔레텍스트', 'TV 전용') },
      ],
      log: [{ kind: 'extra', text: '지금 우리가 설계하는 건 예순 넘은 분들을 위한 거예요', outcome: '등록', reason: '어르신용 리모컨을 따로 내놓자는 제안', agenda: 0 }],
      tasks: [{ title: '부품 콘셉트', owner: '한지호', due: '11/24', evidence: '다음 회의까지 산업 디자이너는 부품 콘셉트를 해 주세요' }],
      summary:
        '마케팅이 리모컨에서 가장 중요한 기능과 대상 고객을 발표하고, 잃어버리지 않게 거치대와 LCD 화면을 넣자고 제안했습니다. 팀은 TV 전용, 60~80세 어르신 대상, 적은 버튼, 충전 거치대, 잃어버렸을 때 울리는 소리, 작은 LCD 화면, 여러 언어 지원으로 정했습니다. 터치스크린 비용과 40대 이상 시장이 작다는 점은 남은 문제입니다.',
      minutes: 36,
    },
    {
      id: 'b1',
      date: '11/16 (월) 15:00',
      topic: '킥오프',
      status: 'done',
      people: PEOPLE,
      agendas: [
        { title: '프로젝트와 역할 소개', subs: done('회사 소개', '역할 나누기') },
        { title: '그림 그리기 연습', subs: done('좋아하는 동물 그리기') },
        { title: '프로젝트 예산', subs: done('판매가', '원가 상한') },
        { title: '기능 이야기', subs: done('여러 기기 조작', '충격과 물에 강함') },
      ],
      log: [],
      tasks: [{ title: '회의록을 프로젝트 폴더에 올리기', owner: '최유진', due: '11/16', evidence: '회의록은 프로젝트 폴더에 올려 둘게요' }],
      summary:
        'PM이 회사와 프로젝트, 팀원 역할을 소개했습니다. 판매가 25유로, 원가 12.5유로 이하, 국제 시장 판매로 정했고, 여러 기기를 조작할 수 있고 충격과 물에 강한 리모컨을 만들기로 했습니다. 배터리 상태 표시의 비용은 남은 문제입니다.',
      minutes: 25,
    },
  ],
}

// 12/01 상세 설계 회의의 예시 발언. TS3003d 실제 발언 순서.
export const B_SCRIPT: ScriptLine[] = [
  { speaker: '윤태오', text: '버튼은 다섯 개만 두고 스크롤 휠을 다는 거죠', done: [0, 0] },
  { speaker: '최유진', text: 'TV 광고나 설명서로 스크롤 휠 쓰는 법을 쉽게 알려 주면 될 것 같아요' },
  { speaker: '최유진', text: '아주 단순하게 하면 돈이 많이 절약돼요. LCD 화면도 남겨서 도움말을 띄울 수 있고요', done: [0, 1] },
  {
    speaker: '한지호',
    text: '거치대는 만들지 않는 걸로 치면요',
    done: [1, 0],
    card: { kind: 'conflict', prior: DECISION, say: '잠깐만요. 지난 회의에서 충전 거치대를 함께 주기로 했습니다. 거치대를 빼는 건가요?' },
  },
  { speaker: '최유진', text: '수출하면 목표는 채울 것 같아요. 특히 미국 쪽이요', done: [1, 1] },
  {
    speaker: '윤태오',
    text: '어차피 스크롤 휠을 넣을 거면 어르신보다는 젊은 사람들한테 맞을 것 같아요',
    card: { kind: 'conflict', prior: DECISION, say: '잠깐만요. 지난 회의에서 주 사용자를 60~80세 어르신으로 정했습니다. 대상을 바꾸는 건가요?' },
  },
  {
    speaker: '최유진',
    text: '그냥 모두를 대상으로 내놓죠. 앞 커버만 바꿔서 시험 삼아 젊은 층도 노려 보고요',
    done: [2, 0],
    card: { kind: 'clarify', prior: DECISION, say: '어느 범위에 적용하는 말인지 골라 주세요.', choices: ['정식 적용', '시험 판매만', '나중에 정함'] },
  },
]
