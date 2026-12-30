// A question to the service from TypeScript, with nothing to install: TOKEN=... node clients/ask.ts "Which papers name Titan?" (Node 23.6 or later)
type Source = { passage: { paper: string; page: number; text: string }; score: number };
export type Answer = { text: string; sources: Source[]; known: boolean; held: boolean };

export async function ask(address: string, token: string, question: string, seconds = 60): Promise<Answer> {
  const answer = await fetch(`${address}/ask`, {
    method: 'POST', signal: AbortSignal.timeout(seconds * 1000),
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` }, body: JSON.stringify({ text: question }),
  });
  if (!answer.ok) throw new Error(`The service answered ${answer.status}.`);
  return await answer.json() as Answer;
}

if (process.argv[1] === import.meta.filename) {
  const said = await ask(process.env.ADDRESS ?? 'http://127.0.0.1:8000', process.env.TOKEN ?? '', process.argv.slice(2).join(' '));
  console.log([said.text, ...said.sources.map(s => `  ${s.passage.paper}, page ${s.passage.page}`)].join('\n'));
}
