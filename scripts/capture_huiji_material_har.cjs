// Optional browser capture for the targets produced by audit_huiji_material_har.py.
// Uses an isolated guest session. Only the article fragment and referenced public images survive.
const fs = require('node:fs')
const path = require('node:path')
const { randomUUID } = require('node:crypto')
const { parseArgs } = require('node:util')
const { setTimeout: delay } = require('node:timers/promises')

const wiki = 'https://res1999.huijiwiki.com/wiki/'
const imageUrl = /^https:\/\/huiji-(?:public|thumb)\.huijistatic\.com\/res1999\/uploads\/[^?#\s]+$/
const recordUrls = /^https:\/\/(?:res1999\.huijiwiki\.com\/wiki\/|huiji-(?:public|thumb)\.huijistatic\.com\/res1999\/uploads\/)[^?#]+$/

function pageUrl(name) {
  if (!name || typeof name !== 'string' || /[\\/?#\x00-\x1f]/.test(name) || /^\.+$/.test(name)) {
    throw new Error('异常页面名')
  }
  return wiki + encodeURIComponent(name)
}

function article(text, row) {
  // Keep the server response, without scripts, user navigation, parser diagnostics or tracking markup.
  const start = text.search(/<div class="mw-content-ltr mw-parser-output"/)
  const end = text.indexOf('<!--', start)
  if (start < 0 || end <= start || !/^<!--\s*NewPP limit report/.test(text.slice(end))) return null
  const fragment = text.slice(start, end)
  if (/<(?:script|input|form|iframe)\b/i.test(fragment)) return null
  const type = row.template === '物品数据' ? 'item-infobox' : 'psych-page'
  if (!fragment.includes('class="' + type) || !fragment.includes('编号ID')) return null
  return fragment
}

function sanitize(entry, content) {
  const common = { headers: [], cookies: [], headersSize: -1 }
  const req = entry.request, res = entry.response
  return {
    startedDateTime: entry.startedDateTime, time: entry.time, timings: entry.timings, cache: {},
    request: { ...common, method: 'GET', httpVersion: req.httpVersion, url: req.url, queryString: [], bodySize: 0 },
    response: { ...common, status: 200, statusText: 'OK', httpVersion: res.httpVersion,
      redirectURL: '', bodySize: res.bodySize, content }
  }
}

function filteredHar(entries, targets) {
  const docs = new Map(), urls = new Set(), images = []
  const valid = entries.filter(e => e.request.method === 'GET' && e.response.status === 200 && e.response.content.text)
  for (const entry of valid) {
    const row = targets.get(entry.request.url)
    const body = entry.response.content
    if (!row || !body.mimeType.startsWith('text/html')) continue
    const raw = body.encoding === 'base64' ? Buffer.from(body.text, 'base64').toString('utf8') : body.text
    const text = article(raw, row)
    if (!text) continue
    docs.set(entry.request.url, sanitize(entry, { text, size: Buffer.byteLength(text),
      mimeType: 'text/html', comment: 'Filtered to mw-parser-output only' }))
    for (const m of text.matchAll(/https:\/\/huiji-(?:public|thumb)\.huijistatic\.com\/res1999\/uploads\/[^"'\s<>]+/g)) {
      if (imageUrl.test(m[0])) urls.add(m[0])
    }
  }
  for (const entry of valid) {
    const url = entry.request.url, body = entry.response.content
    if (!urls.has(url) || !['image/png', 'image/webp'].includes(body.mimeType) || body.encoding !== 'base64') continue
    images.push(sanitize(entry, { text: body.text, size: body.size, mimeType: body.mimeType, encoding: 'base64' }))
    urls.delete(url)
  }
  return { log: { version: '1.2', creator: { name: 'material-capture-filter', version: '1' },
    entries: [...docs.values(), ...images] } }
}

function pending(plan, dir) {
  const pages = new Map(plan.targets.filter(r => !r.page).map(row => [pageUrl(row.name), row]))
  for (const file of fs.readdirSync(dir).filter(f => /^materials-[a-f0-9-]+\.har$/.test(f))) {
    const { log } = JSON.parse(fs.readFileSync(path.join(dir, file), 'utf8'))
    for (const e of log.entries) {
      const row = pages.get(e.request.url)
      const body = e.response.content
      if (row && e.response.status === 200 && body.mimeType === 'text/html' &&
          body.text.includes('mw-parser-output') && body.text.includes('编号ID')) pages.delete(e.request.url)
    }
  }
  return [...pages]
}

async function capture(chromium, jobs, dir, interactive) {
  const id = randomUUID()
  const tmp = path.join(dir, id + '.tmp')
  const browser = await chromium.launch({ headless: !interactive })
  const done = new Map()
  let context
  try {
    // Request the high-resolution rendition when the gallery provides a 2x srcset.
    context = await browser.newContext({ deviceScaleFactor: 2,
      recordHar: { path: tmp, content: 'embed', urlFilter: recordUrls } })
    const page = await context.newPage()
    for (const [url, row] of jobs) {
      if (done.size) await delay(2000)
      const response = await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 45000 })
      const status = response?.status()
      if (status === 403 && interactive && /Just a moment/i.test(await page.title())) {
        console.log('页面需要人工验证。请在浏览器中完成，最多等待 120 秒。')
      } else if (status !== 200) {
        throw new Error(row.name + ' 返回 HTTP ' + status + '，采集停止')
      }
      const selector = row.template === '物品数据' ? '.item-infobox-content' : '.psych-page .equip-infobox'
      const card = page.locator('.mw-parser-output ' + selector).first()
      await card.waitFor({ state: 'attached', timeout: interactive ? 120000 : 12000 })
      if (page.url() !== url || !(await card.textContent()).includes('编号ID')) {
        throw new Error('详情页身份需复核 ' + row.name)
      }
      const gallery = page.locator('.mw-parser-output .gallery')
      if (await gallery.count()) await gallery.last().scrollIntoViewIfNeeded({ timeout: 5000 })
      await page.waitForLoadState('load', { timeout: 30000 })
      await delay(750)
      done.set(url, row)
      console.log(done.size + '/' + jobs.length, row.name)
    }
  } finally {
    try {
      if (context) await context.close()
      if (done.size) {
        const har = filteredHar(JSON.parse(fs.readFileSync(tmp, 'utf8')).log.entries, done)
        const pages = har.log.entries.filter(e => e.response.content.mimeType === 'text/html').length
        if (pages) {
          const dest = path.join(dir, 'materials-' + id + '.har')
          fs.writeFileSync(dest, JSON.stringify(har), { flag: 'wx' })
          console.log('已保存 ' + pages + ' 页', dest)
        }
        if (pages !== done.size) throw new Error('部分页面未通过正文校验，请检查模板变化')
      }
    } finally {
      if (fs.existsSync(tmp)) fs.unlinkSync(tmp)
      await browser.close()
    }
  }
}

async function main() {
  const { values, positionals } = parseArgs({ allowPositionals: true, options: {
    interactive: { type: 'boolean' }, limit: { type: 'string' }, list: { type: 'boolean' }
  } })
  const limit = Number(values.limit || '20')
  if (positionals.length !== 1 || !Number.isSafeInteger(limit) || limit < 1) {
    throw new Error('node scripts/capture_huiji_material_har.cjs <capture-plan.json> [--interactive] [--limit 20] [--list]')
  }
  const plan = JSON.parse(fs.readFileSync(positionals[0], 'utf8'))
  const dir = path.resolve(path.dirname(positionals[0]), '..', '补抓')
  fs.mkdirSync(dir, { recursive: true })
  const missing = pending(plan, dir)
  console.log('待采集', missing.length)
  if (values.list) return console.log(missing.map(([,r]) => r.name).join('、'))
  if (!missing.length) return
  const search = [path.resolve(__dirname, '../frontend/react-app'), path.resolve('frontend/react-app'), process.cwd()]
  const { chromium } = require(require.resolve('playwright', { paths: search }))
  await capture(chromium, missing.slice(0, limit), dir, values.interactive)
}

module.exports = { article, filteredHar, pending, pageUrl, capture }
if (require.main === module) main().catch(error => { console.error(error.message); process.exitCode = 1 })
