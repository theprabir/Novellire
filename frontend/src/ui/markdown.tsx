/** Render assistant text as Markdown, with no raw HTML allowed. */

import Markdown from "react-markdown";

interface MarkdownTextProps {
  text: string;
}

export function MarkdownText({ text }: MarkdownTextProps) {
  return (
    <div className="markdown">
      <Markdown>{text}</Markdown>
    </div>
  );
}
