import { go, ThemeButton, type Ctx } from '../App'
import { Btn, GAP } from '../ui'
import { PROVIDER_LABEL, ProviderMark } from './ProviderMark'

// 마이페이지: 사이드바 없이 혼자 뜨는 문서. 내 정보 → 내 프로젝트 → 화면 → 로그아웃.
// 결과 보고서와 같은 글자 · 간격 규칙(report 클래스)을 쓴다.
export default function MyPage({ ctx }: { ctx: Ctx }) {
  const { member, project } = ctx

  return (
    <div className="solo-screen">
      <header className="solo-bar">
        <a className="solo-back" href="#/">
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M19 12H5M11 6l-6 6 6 6" />
          </svg>
          회의 목록
        </a>
        <ThemeButton ctx={ctx} />
      </header>

      <main className="report">
        <header className="me-head">
          <span className="avatar" data-size="lg" aria-hidden="true">{member.provider === 'naver' ? 'N' : 'G'}</span>
          <div>
            <h1>마이페이지</h1>
            <p className="me-provider">
              <ProviderMark provider={member.provider} />
              {PROVIDER_LABEL[member.provider]} 계정으로 로그인함
            </p>
          </div>
        </header>

        <section>
          <h2>내 프로젝트</h2>
          <ul className="report-list">
            <li>
              <button type="button" className="me-row" onClick={() => go('/')}>
                <p>{project.name}</p>
                <span>
                  {project.plan}
                  {GAP}이번 달 <span className="num">{project.usedHours} / {project.limitHours}</span>시간
                  {GAP}회의 {project.meetings.length}건
                </span>
              </button>
            </li>
          </ul>
        </section>

        <section>
          <h2>이용권</h2>
          <div className="report-h">
            <p className="me-text">
              지금 보고 있는 {ctx.project.name}은 {ctx.project.plan}을 쓰고 있습니다.
            </p>
            <Btn onClick={() => go('/plan')}>이용권 보기</Btn>
          </div>
        </section>

        <section>
          <h2>화면</h2>
          <div className="report-h">
            <p className="me-text">{ctx.dark ? '어두운 화면' : '밝은 화면'}을 쓰고 있습니다.</p>
            <ThemeButton ctx={ctx} />
          </div>
        </section>

        <section>
          <div className="report-h">
            <p className="me-text">이 브라우저에서 로그아웃합니다.</p>
            <Btn onClick={ctx.logout}>로그아웃</Btn>
          </div>
        </section>
      </main>
    </div>
  )
}
