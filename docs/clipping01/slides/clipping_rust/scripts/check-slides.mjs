import { readFileSync } from 'node:fs'
const s = readFileSync(new URL('../slides.md', import.meta.url), 'utf8')
const slides = s.split(/^---\\s*$/m).length
const checks = {
  'frontmatter': s.startsWith('---\n'),
  'slide sections': (s.match(/^---$/gm)||[]).length >= 40,
  'balanced HTML notes': (s.match(/<!--/g)||[]).length === (s.match(/-->/g)||[]).length,
  'no Mermaid overflow': !s.includes('```mermaid'),
  'no placeholder URLs': !s.includes('<URL_VIDEO>'),
  'codebox fenced': [...s.matchAll(/<div[^>]*class="codebox[^>]*>([\s\S]*?)<\/div>/g)].every(m => /^\s*```[a-z]+\n[\s\S]*\n```\s*$/.test(m[1])),
  'content': s.includes('Ownership') && s.includes('M5') && s.includes('Ollama'),
}
for (const [name,ok] of Object.entries(checks)) console.log(`${ok ? 'OK' : 'FAIL'} ${name}`)
if (Object.values(checks).includes(false)) process.exitCode=1
