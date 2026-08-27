const form = document.querySelector('#search-form');
const input = document.querySelector('#query');
const button = document.querySelector('#submit');
const status = document.querySelector('#status');
const answerBox = document.querySelector('#answer');
const answerText = document.querySelector('#answer-text');
const sourcesTitle = document.querySelector('#sources-title');
const results = document.querySelector('#results');

function renderSources(items) {
  results.replaceChildren();
  sourcesTitle.hidden = !items.length;
  items.forEach(item => {
    const card = document.createElement('article');
    card.className = 'card';
    const head = document.createElement('div');
    head.className = 'card-head';
    const title = document.createElement('h3');
    title.textContent = item.question;
    const score = document.createElement('span');
    score.textContent = `${Math.round(item.score * 100)}%`;
    head.append(title, score);
    const answer = document.createElement('p');
    answer.textContent = item.answer;
    const meta = document.createElement('small');
    meta.textContent = `分類：${item.category || '未分類'}`;
    card.append(head, answer, meta);
    if (item.url) {
      const link = document.createElement('a');
      link.href = item.url;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = '查看相關網頁 →';
      card.append(link);
    }
    results.append(card);
  });
}

function handleEvent(name, data) {
  if (name === 'sources') {
    renderSources(data.results);
    status.textContent = data.results.length ? '正在產生回答…' : '';
    answerBox.hidden = false;
  } else if (name === 'token') {
    answerText.textContent += data.text;
  } else if (name === 'error') {
    status.textContent = `發生錯誤：${data.detail}`;
  } else if (name === 'done') {
    status.textContent = '';
  }
}

form.addEventListener('submit', async (e) => {
  e.preventDefault();
  const query = input.value.trim();
  if (!query) return;
  button.disabled = true;
  status.textContent = '搜尋中…';
  answerText.textContent = '';
  answerBox.hidden = true;
  sourcesTitle.hidden = true;
  results.replaceChildren();

  try {
    const response = await fetch('/api/ask', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ query, limit: 5, stream: true }),
    });
    if (!response.ok) {
      const detail = await response.json().catch(() => ({}));
      throw new Error(detail.detail || '查詢失敗');
    }

    const reader = response.body.getReader();
    const decoder = new TextDecoder();
    let buffer = '';
    while (true) {
      const { done, value } = await reader.read();
      if (done) break;
      buffer += decoder.decode(value, { stream: true });
      // chunk 不保證切在事件邊界上,最後一塊可能不完整,留到下一輪再處理。
      // 漏掉這個 buffer 機制,長回答會偶發掉字。
      const frames = buffer.split('\n\n');
      buffer = frames.pop();
      for (const frame of frames) {
        const n = frame.match(/^event: (.+)$/m);
        const d = frame.match(/^data: (.+)$/m);
        if (n && d) handleEvent(n[1], JSON.parse(d[1]));
      }
    }
  } catch (err) {
    status.textContent = `發生錯誤：${err.message}`;
  } finally {
    button.disabled = false;
  }
});
