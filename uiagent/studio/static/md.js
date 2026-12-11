// Minimal Markdown → HTML for chat answers and App Model pages. Escapes all HTML first, so model
// output can never inject markup. Supports: headings, paragraphs, lists (nested by indent), fenced
// code (with data-lang + index for actions), tables, blockquotes, hr, inline code, bold, italic, links.
(function () {
  const esc = s => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  function inline(s) {
    const codes = [];
    s = s.replace(/`([^`]+)`/g, (_, c) => { codes.push(c); return `\u0000${codes.length - 1}\u0000`; });
    s = esc(s)
      .replace(/\*\*([^*]+)\*\*/g, "<strong>$1</strong>")
      .replace(/(^|[^*\w])\*([^*\s][^*]*)\*(?=[^*\w]|$)/g, "$1<em>$2</em>")
      .replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, t, u) => {
        const safe = /^(https?:|mailto:)/i.test(u);
        return safe ? `<a href="${u}" target="_blank" rel="noopener">${t}</a>` : `<a class="doc-link" data-path="${u}">${t}</a>`;
      });
    return s.replace(/\u0000(\d+)\u0000/g, (_, i) => `<code>${esc(codes[+i])}</code>`);
  }

  function table(rows) {
    const cells = r => r.trim().replace(/^\||\|$/g, "").split("|").map(c => c.trim());
    const head = cells(rows[0]);
    const body = rows.slice(2).map(cells);
    return `<div class="table-wrap"><table><thead><tr>${head.map(h => `<th>${inline(h)}</th>`).join("")}</tr></thead><tbody>` +
      body.map(r => `<tr>${r.map(c => `<td>${inline(c)}</td>`).join("")}</tr>`).join("") + "</tbody></table></div>";
  }

  function list(lines) {
    // lines: [{indent, ordered, text}]
    let html = "", stack = [];
    for (const l of lines) {
      while (stack.length && l.indent < stack[stack.length - 1].indent) html += `</li></${stack.pop().tag}>`;
      const top = stack[stack.length - 1];
      if (!top || l.indent > top.indent) {
        const tag = l.ordered ? "ol" : "ul";
        stack.push({ indent: l.indent, tag });
        html += `<${tag}><li>`;
      } else html += "</li><li>";
      html += inline(l.text);
    }
    while (stack.length) html += `</li></${stack.pop().tag}>`;
    return html;
  }

  window.renderMarkdown = function (src, opts = {}) {
    const lines = String(src || "").replace(/\r\n/g, "\n").split("\n");
    let out = "", i = 0, codeIndex = 0;
    const para = [];
    const flush = () => { if (para.length) { out += `<p>${inline(para.join(" "))}</p>`; para.length = 0; } };
    while (i < lines.length) {
      const line = lines[i];
      const fence = line.match(/^\s*(```+|~~~+)\s*([\w+-]*)/);
      if (fence) {
        flush();
        const lang = fence[2] || "", body = [];
        i++;
        while (i < lines.length && !lines[i].trim().startsWith(fence[1])) body.push(lines[i++]);
        const open = i >= lines.length; // still streaming
        i++;
        const code = body.join("\n");
        out += (opts.code ? opts.code(code, lang, codeIndex++, open) :
          `<pre><code data-lang="${esc(lang)}">${esc(code)}</code></pre>`);
        continue;
      }
      if (/^\s*$/.test(line)) { flush(); i++; continue; }
      const h = line.match(/^(#{1,6})\s+(.*)$/);
      if (h) { flush(); out += `<h${h[1].length}>${inline(h[2])}</h${h[1].length}>`; i++; continue; }
      if (/^\s*([-*_])\s*\1\s*\1[\s\1]*$/.test(line)) { flush(); out += "<hr>"; i++; continue; }
      if (/^\s*\|.*\|\s*$/.test(line) && i + 1 < lines.length && /^\s*\|?\s*:?-{2,}/.test(lines[i + 1])) {
        flush();
        const rows = [];
        while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(lines[i++]);
        out += table(rows);
        continue;
      }
      if (/^\s*>/.test(line)) {
        flush();
        const q = [];
        while (i < lines.length && /^\s*>/.test(lines[i])) q.push(lines[i++].replace(/^\s*>\s?/, ""));
        out += `<blockquote>${window.renderMarkdown(q.join("\n"))}</blockquote>`;
        continue;
      }
      if (/^\s*([-*+]|\d+[.)])\s+/.test(line)) {
        flush();
        const items = [];
        while (i < lines.length && (/^\s*([-*+]|\d+[.)])\s+/.test(lines[i]) || (/^\s{2,}\S/.test(lines[i]) && items.length))) {
          const m = lines[i].match(/^(\s*)([-*+]|\d+[.)])\s+(.*)$/);
          if (m) items.push({ indent: m[1].length, ordered: /\d/.test(m[2]), text: m[3] });
          else items[items.length - 1].text += " " + lines[i].trim();
          i++;
        }
        out += list(items);
        continue;
      }
      para.push(line.trim());
      i++;
    }
    flush();
    return out;
  };
  window.escapeHtml = esc;
})();
