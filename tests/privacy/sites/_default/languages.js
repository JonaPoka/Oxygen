// Draws text of several scripts. Used by languages.html, and as a worker.

const SAMPLES = {
  Japanese: "かなカナ",
  Korean: "안녕하세요",
  Hebrew: "שלום",
  Arabic: "سلام",
  Ethiopic: "ሰላም",
  Chinese: "汉语漢語",
};

// A font with each script that every Windows PC has.
const WINDOWS_FONTS = {
  Japanese: "Yu Gothic Regular",
  Korean: "Malgun Gothic",
  Hebrew: "Arial",
  Arabic: "Arial",
  Ethiopic: "Ebrima",
  Chinese: "Microsoft YaHei",
};

function hashPixels(canvas) {
  const {data} = canvas.getContext("2d").getImageData(0, 0, 300, 60);
  let hash = 0x811c9dc5;
  for (const value of data) {
    hash = Math.imul(hash ^ value, 0x01000193) >>> 0;
  }
  return hash.toString(16);
}

function drawWithCanvas(family, text) {
  const canvas = new OffscreenCanvas(300, 60);
  const context = canvas.getContext("2d");
  context.font = `32px "${family}"`;
  context.fillText(text, 5, 42);
  return hashPixels(canvas);
}

// For each script, which fonts of `names` have its characters. For the others the
// browser uses the next font of the list. This is the same font twice here, in two
// sizes, so the text only looks the same if it doesn't come from there.
async function findFontsWithGlyphs(names) {
  const result = {};
  for (const [script, text] of Object.entries(SAMPLES)) {
    for (const [name, size] of [["small", "50%"], ["big", "150%"]]) {
      const font = new FontFace(`${script} ${name}`, `local("${WINDOWS_FONTS[script]}")`,
                                {sizeAdjust: size});
      document.fonts.add(await font.load());
    }
    result[script] = names.filter(
        name => drawWithCanvas(`${name}", "${script} small`, text) ===
                drawWithCanvas(`${name}", "${script} big`, text));
  }
  return result;
}

// For each script, what its text looks like in the fonts that have it, and in an
// invented font, for which the browser has to find one.
async function drawSamples(fontsByScript, draw) {
  const result = {};
  for (const [script, text] of Object.entries(SAMPLES)) {
    const fonts = {};
    for (const name of fontsByScript[script]) {
      fonts[name] = await draw(name, text);
    }
    result[script] = {
      fallback: await draw("No Such Font", text),
      blank: await draw("No Such Font", ""),
      // No font has this character.
      missing: await draw("No Such Font", "\u{10FFFE}".repeat([...text].length)),
      fonts,
    };
  }
  return result;
}

if (self.WorkerGlobalScope) {
  self.onmessage = async event => {
    self.postMessage(await drawSamples(event.data, drawWithCanvas));
  };
}
