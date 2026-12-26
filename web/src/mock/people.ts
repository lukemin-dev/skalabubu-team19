// 세부 안건을 만드는 짧은 도구. todo 는 아직 안 다룬 것, done 은 다룬 것.
export const todo = (...texts: string[]) => texts.map((text) => ({ text, done: false }))
export const done = (...texts: string[]) => texts.map((text) => ({ text, done: true }))
