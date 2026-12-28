// Runs in the page that holds the rendered cards, after fonts and images have loaded.
// Returns what check_cards.py reads: each card's size, and the box of every block of text
// and every photo, measured from the card's top-left corner.
//
//   await page.addScriptTag({ path: '<skill-dir>/scripts/card_boxes.js' });
//   const cards = await page.evaluate(() => cardBoxes('.card'));
//
// A text block is the outermost element that holds text of its own, measured around the
// text and not around the element, so a short line in a wide column is a short box. A photo
// is an <img> outside any text block. Mark a headline that is meant to sit on its photo
// with data-over-photo. Text typed straight into the card element is refused: wrap it.
function cardBoxes(cardSelector) {
  const alpha = (color) => {
    const parts = color.match(/[\d.]+%?/g) || [];
    if (!/^rgba?\(/.test(color) || parts.length < 4) return color === 'transparent' ? 0 : 1;
    return parts[3].endsWith('%') ? parseFloat(parts[3]) / 100 : parseFloat(parts[3]);
  };
  // The solid colour behind an element, or null when a picture, a gradient or a
  // see-through layer is behind it and a colour pair cannot describe the contrast.
  const colourBehind = (element, card) => {
    for (let behind = element; ; behind = behind.parentElement) {
      const style = getComputedStyle(behind);
      if (style.backgroundImage !== 'none') return null;
      const solid = alpha(style.backgroundColor);
      if (solid === 1) return style.backgroundColor;
      if (solid > 0 || behind === card) return null;
    }
  };
  return [...document.querySelectorAll(cardSelector)].map((card, index) => {
    const name = card.id || String(index + 1);
    if ([...card.childNodes].some((node) => node.nodeType === 3 && node.data.trim())) {
      throw new Error(`card ${name}: wrap the text that sits directly in the card element`);
    }
    const frame = card.getBoundingClientRect();
    const place = (rect) => ({
      x: rect.left - frame.left, y: rect.top - frame.top, w: rect.width, h: rect.height,
    });
    const blocks = [];
    const boxes = [];
    for (const element of card.querySelectorAll('*')) {
      const ownText = [...element.childNodes].some((node) => node.nodeType === 3 && node.data.trim());
      if (!ownText || blocks.some((block) => block.contains(element))) continue;
      const range = document.createRange();
      range.selectNodeContents(element);
      const rect = range.getBoundingClientRect();
      if (!rect.width || !rect.height) continue; // not rendered, such as <style> or display:none
      blocks.push(element);
      // A font's glyph box is taller than a tight line, so two lines of one heading would
      // seem to collide. Trim a horizontal, unscaled block to its line boxes.
      const style = getComputedStyle(element);
      const glyphHeight = range.getClientRects()[0]?.height ?? 0;
      const plain = style.writingMode === 'horizontal-tb' && style.transform === 'none';
      const trim = (plain && Math.max(0, (glyphHeight - parseFloat(style.lineHeight)) / 2)) || 0;
      const overPhoto = element.closest('[data-over-photo]') !== null;
      boxes.push({
        kind: 'text', ...place(new DOMRect(rect.x, rect.y + trim, rect.width, rect.height - 2 * trim)),
        color: style.color,
        background: overPhoto ? null : colourBehind(element, card),
        over_photo: overPhoto,
      });
    }
    for (const image of card.querySelectorAll('img')) {
      const rect = image.getBoundingClientRect();
      if (rect.width && rect.height && !blocks.some((block) => block.contains(image))) {
        boxes.push({ kind: 'photo', ...place(rect) });
      }
    }
    return { name, width: frame.width, height: frame.height, boxes };
  });
}
