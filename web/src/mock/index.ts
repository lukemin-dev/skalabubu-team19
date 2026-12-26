// 데모 모드에서 화면이 쓰는 회의 기록. 서버 없이 돌아가도록 프론트에 함께 묶는다.
// 세 회사 모두 AMI 회의 말뭉치(CC BY 4.0)의 실제 회의를 한국어로 옮겨 줄인 것이다. 출처는 README.md.
import type { Company, Project, ScriptLine } from '../data'
import { A, A_SCRIPT } from './a-remote'
import { B, B_SCRIPT } from './b-senior'
import { C, C_SCRIPT } from './c-business'
import { TRANSCRIPTS } from './transcripts'

// 끝난 회의에는 회의록(대화)을 붙인다. '회의 다시 보기'가 이걸 그린다.
const withChat = (p: Project): Project => ({ ...p, meetings: p.meetings.map((m) => (TRANSCRIPTS[m.id] ? { ...m, chat: TRANSCRIPTS[m.id] } : m)) })

export const PROJECTS: Record<Company, Project> = { A: withChat(A), B: withChat(B), C: withChat(C) }
export const SCRIPTS: Record<Company, ScriptLine[]> = { A: A_SCRIPT, B: B_SCRIPT, C: C_SCRIPT }
