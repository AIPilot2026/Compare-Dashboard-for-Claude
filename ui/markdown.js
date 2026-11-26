"use strict";

// Kleiner, sicherer Markdown-Renderer (Phase 5).
// Baut DOM-Knoten statt HTML-Text – Inhalte aus Dateien können so keinen
// Code in die Seite einschleusen. Unterstützt: Überschriften, Absätze,
// Listen, Zitate, Code-Blöcke, Trennlinien, Tabellen sowie `code`,
// **fett**, *kursiv* und [Links](https://…).

(function () {
  function node(tag, cls, text) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text !== undefined) n.textContent = text;
    return n;
  }

  const INLINE = /(`[^`]+`)|(\*\*[^*]+\*\*)|(\*[^*\s][^*]*\*)|(\[[^\]]+\]\([^)\s]+\))/g;

  function inline(text) {
    const frag = document.createDocumentFragment();
    let last = 0;
    for (const m of text.matchAll(INLINE)) {
      if (m.index > last) frag.append(text.slice(last, m.index));
      const t = m[0];
      if (m[1]) frag.append(node("code", null, t.slice(1, -1)));
      else if (m[2]) { const b = node("strong"); b.append(inline(t.slice(2, -2))); frag.append(b); }
      else if (m[3]) { const i = node("em"); i.append(inline(t.slice(1, -1))); frag.append(i); }
      else {
        const label = t.slice(1, t.indexOf("]"));
        const href = t.slice(t.indexOf("(") + 1, -1);
        if (/^https?:\/\//i.test(href)) {
          const a = node("a", null, label);
          a.href = href; a.target = "_blank"; a.rel = "noopener noreferrer";
          frag.append(a);
        } else {
          const s = node("span", "md-link", label);
          s.title = href;
          frag.append(s);
        }
      }
      last = m.index + t.length;
    }
    if (last < text.length) frag.append(text.slice(last));
    return frag;
  }

  function splitFrontmatter(text) {
    if (!text.startsWith("---")) return [null, text];
    const end = text.indexOf("\n---", 3);
    if (end === -1) return [null, text];
    const after = text.indexOf("\n", end + 4);
    return [text.slice(3, end).trim(), after === -1 ? "" : text.slice(after + 1)];
  }

  function render(text) {
    const root = node("div", "md");
    const [front, body] = splitFrontmatter(text || "");
    if (front) root.append(node("pre", "md-front", front));

    const lines = body.replace(/\r\n?/g, "\n").split("\n");
    let i = 0;
    const isBlockStart = (l) => /^(#{1,6}\s|```|>|\s*[-*+]\s|\s*\d+[.)]\s|\|)/.test(l) || /^(-{3,}|\*{3,})\s*$/.test(l);

    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) { i++; continue; }

      let m;
      if ((m = line.match(/^(#{1,6})\s+(.*)$/))) {
        const h = node(`h${m[1].length}`);
        h.append(inline(m[2].replace(/\s+#+\s*$/, "")));
        root.append(h); i++; continue;
      }
      if (line.startsWith("```")) {
        const buf = []; i++;
        while (i < lines.length && !lines[i].startsWith("```")) buf.push(lines[i++]);
        i++;
        const pre = node("pre", "md-code"); pre.append(node("code", null, buf.join("\n")));
        root.append(pre); continue;
      }
      if (/^(-{3,}|\*{3,})\s*$/.test(line)) { root.append(node("hr")); i++; continue; }
      if (line.startsWith(">")) {
        const q = node("blockquote");
        const buf = [];
        while (i < lines.length && lines[i].startsWith(">")) buf.push(lines[i++].replace(/^>\s?/, ""));
        q.append(render(buf.join("\n")));
        root.append(q); continue;
      }
      if (/^\s*([-*+]|\d+[.)])\s/.test(line)) {
        const ordered = /^\s*\d+[.)]\s/.test(line);
        const list = node(ordered ? "ol" : "ul");
        while (i < lines.length && /^\s*([-*+]|\d+[.)])\s/.test(lines[i])) {
          const li = node("li");
          const content = lines[i].replace(/^\s*([-*+]|\d+[.)])\s/, "");
          const box = content.match(/^\[( |x|X)\]\s(.*)$/);
          if (box) {
            li.append(box[1] === " " ? "☐ " : "☑ ");
            li.append(inline(box[2]));
          } else li.append(inline(content));
          list.append(li); i++;
        }
        root.append(list); continue;
      }
      if (line.startsWith("|")) {
        const rows = [];
        while (i < lines.length && lines[i].startsWith("|")) rows.push(lines[i++]);
        const cells = (r) => r.replace(/^\||\|\s*$/g, "").split("|").map((c) => c.trim());
        const table = node("table", "md-table");
        rows.forEach((r, idx) => {
          if (idx === 1 && /^\|?\s*:?-+/.test(r)) return;
          const tr = node("tr");
          cells(r).forEach((c) => { const td = node(idx === 0 ? "th" : "td"); td.append(inline(c)); tr.append(td); });
          table.append(tr);
        });
        root.append(table); continue;
      }
      const buf = [];
      while (i < lines.length && lines[i].trim() && !isBlockStart(lines[i])) buf.push(lines[i++]);
      if (!buf.length) buf.push(lines[i++]);
      const p = node("p");
      p.append(inline(buf.join(" ")));
      root.append(p);
    }
    return root;
  }

  window.renderMarkdown = render;
})();
