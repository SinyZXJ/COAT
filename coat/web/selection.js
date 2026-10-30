// Textareas normalize CRLF to LF and expose UTF-16 positions. The source contract
// counts Unicode code points in the original text, including both CRLF characters.
export function sourceOffset(text, textareaOffset) {
  let position = 0;
  let codepoints = 0;
  let normalizedUnits = 0;
  while (position < text.length && normalizedUnits < textareaOffset) {
    if (text[position] === '\r' && text[position + 1] === '\n') {
      position += 2;
      codepoints += 2;
      normalizedUnits += 1;
    } else {
      const units = text.codePointAt(position) > 0xffff ? 2 : 1;
      position += units;
      normalizedUnits += units;
      codepoints += 1;
    }
  }
  return codepoints;
}
