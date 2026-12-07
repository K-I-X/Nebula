// Checks Nebula's Markdown renderer (in index.html) without a browser: node ui/markdown_test.mjs
import { readFileSync } from 'node:fs';
import assert from 'node:assert/strict';

const page = readFileSync(new URL('index.html', import.meta.url), 'utf8');
const code = page.match(/const esc = .*\n/)[0] + page.slice(page.indexOf('function inline('), page.indexOf('const md = '));
const md = new Function(`${code}; return (text) => blocks(esc(text).split('\\n'));`)();

const pre = (lang, body) => `<pre><span class="lang">${lang}</span><button class="copy" type="button">Copy</button><code>${body}</code></pre>`;
const cases = [
  ['Steps:\n1. One\n2. Two', '<p>Steps:</p><ol><li>One</li><li>Two</li></ol>'],
  ['- a\n  - b\n  - c\n- d', '<ul><li>a<ul><li>b</li><li>c</li></ul></li><li>d</li></ul>'],
  ['1. a\n\n2. b', '<ol><li>a</li><li>b</li></ol>'],
  ['3. x\n4. y', '<ol start="3"><li>x</li><li>y</li></ol>'],
  ['## Title', '<h4>Title</h4>'],
  ['**b** *i* _u_ ~~s~~ `c*d*`', '<p><strong>b</strong> <em>i</em> <em>u</em> <del>s</del> <code>c*d*</code></p>'],
  ['**`index.html`**: the page', '<p><strong><code>index.html</code></strong>: the page</p>'],
  ['`**not bold**`', '<p><code>**not bold**</code></p>'],
  ['my_var_name and 2 * 3 * 4', '<p>my_var_name and 2 * 3 * 4</p>'],
  ['```lua\nprint("hi")\n```', pre('lua', 'print(&quot;hi&quot;)')],
  ['```\nx = 1', pre('', 'x = 1')], // still streaming
  ['| A | B |\n|---|---|\n| 1 | **2** |', '<div class="table"><table><thead><tr><th>A</th><th>B</th></tr></thead><tbody><tr><td>1</td><td><strong>2</strong></td></tr></tbody></table></div>'],
  ['> wise\n> words', '<blockquote><p>wise<br>words</p></blockquote>'],
  ['a\n\n---\n\nb', '<p>a</p><hr><p>b</p>'],
  ['[site](https://example.com/?a=1&b=2)', '<p><a href="https://example.com/?a=1&amp;b=2" target="_blank" rel="noopener">site</a></p>'],
  // A reply can never inject HTML or script links.
  ['[x](javascript:alert(1))', '<p>[x](javascript:alert(1))</p>'],
  ['<img src=x onerror=alert(1)>', '<p>&lt;img src=x onerror=alert(1)&gt;</p>'],
  ['| <b>x</b> |\n|---|\n| y |\n\n```\n<script>\n```', '<div class="table"><table><thead><tr><th>&lt;b&gt;x&lt;/b&gt;</th></tr></thead><tbody><tr><td>y</td></tr></tbody></table></div>' + pre('', '&lt;script&gt;')],
];
for (const [input, want] of cases) assert.equal(md(input), want, input);
console.log(`markdown: ${cases.length} cases pass`);
