import { Fragment } from "react";

/**
 * Deliberately tiny markdown renderer — no library.
 *
 * The knowledge base is authored in-repo and only ever uses headings, blank-line
 * paragraphs and dash bullets, so a block-level formatter covers it. Everything
 * else falls through as plain text: no HTML is ever constructed from the
 * document body, which keeps a KB doc from becoming an injection surface in a
 * console that reviews prompt-injection scenarios.
 */

type Block =
  | { kind: "heading"; level: 1 | 2 | 3; text: string }
  | { kind: "list"; items: string[] }
  | { kind: "para"; text: string };

function parse(body: string): Block[] {
  const blocks: Block[] = [];
  // Blank lines separate blocks; a heading is always its own block.
  const lines = body.replace(/\r\n/g, "\n").split("\n");
  let para: string[] = [];
  let list: string[] = [];

  const flush = () => {
    if (list.length) {
      blocks.push({ kind: "list", items: list });
      list = [];
    }
    if (para.length) {
      blocks.push({ kind: "para", text: para.join(" ") });
      para = [];
    }
  };

  for (const raw of lines) {
    const line = raw.trimEnd();
    if (line.trim() === "") {
      flush();
      continue;
    }
    const heading = /^(#{1,3})\s+(.*)$/.exec(line);
    if (heading?.[1] && heading[2]) {
      flush();
      blocks.push({
        kind: "heading",
        level: heading[1].length as 1 | 2 | 3,
        text: heading[2].trim(),
      });
      continue;
    }
    const bullet = /^\s*[-*]\s+(.*)$/.exec(line);
    if (bullet?.[1]) {
      if (para.length) flush();
      list.push(bullet[1].trim());
      continue;
    }
    if (list.length) flush();
    para.push(line.trim());
  }
  flush();
  return blocks;
}

export function Prose({ body }: { body: string }) {
  const blocks = parse(body);

  return (
    <div className="max-w-prose">
      {blocks.map((b, i) => (
        <Fragment key={i}>
          {b.kind === "heading" ? (
            b.level === 1 ? (
              <h2 className="mt-5 mb-2 border-b border-border pb-1.5 text-base font-semibold text-text first:mt-0">
                {b.text}
              </h2>
            ) : b.level === 2 ? (
              <h3 className="mt-4 mb-1.5 text-[13px] font-semibold tracking-wide text-text uppercase first:mt-0">
                {b.text}
              </h3>
            ) : (
              <h4 className="mt-3 mb-1 text-[13px] font-semibold text-muted first:mt-0">
                {b.text}
              </h4>
            )
          ) : b.kind === "list" ? (
            <ul className="my-2 space-y-1 pl-4">
              {b.items.map((item, j) => (
                <li
                  key={j}
                  className="relative text-[13px] leading-relaxed text-muted before:absolute before:-left-3.5 before:text-accent before:content-['—']"
                >
                  {item}
                </li>
              ))}
            </ul>
          ) : (
            <p className="my-2 text-[13px] leading-relaxed text-muted">
              {b.text}
            </p>
          )}
        </Fragment>
      ))}
    </div>
  );
}
