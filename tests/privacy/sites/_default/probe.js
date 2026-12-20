// Reads the surfaces fingerprinting scripts use. Runs in pages, frames and
// workers; probe() returns hashes and values for the test runner to compare.

const WIDTH = 240;
const HEIGHT = 60;

async function hash(data) {
  const digest = await crypto.subtle.digest("SHA-256", data);
  return Array.from(new Uint8Array(digest, 0, 8),
                    byte => byte.toString(16).padStart(2, "0")).join("");
}

// Encodes the memory of a typed array, such as pixels or audio samples.
function toBase64(array) {
  let binary = "";
  for (const byte of new Uint8Array(array.buffer)) {
    binary += String.fromCharCode(byte);
  }
  return btoa(binary);
}

function newCanvas(width = WIDTH, height = HEIGHT) {
  return self.document
      ? Object.assign(document.createElement("canvas"), {width, height})
      : new OffscreenCanvas(width, height);
}

// Decodes a PNG without going through a canvas, which may add noise of its own.
// Enough for what browsers write: 8-bit RGB or RGBA, not interlaced.
async function decodePng(bytes) {
  const view = new DataView(bytes.buffer, bytes.byteOffset, bytes.length);
  const width = view.getUint32(16);
  const height = view.getUint32(20);
  const channels = bytes[25] === 6 ? 4 : 3;
  const compressed = [];
  for (let offset = 8; offset < bytes.length;) {
    const length = view.getUint32(offset);
    const type = String.fromCharCode(...bytes.subarray(offset + 4, offset + 8));
    if (type === "IDAT") {
      compressed.push(bytes.subarray(offset + 8, offset + 8 + length));
    }
    offset += 12 + length;
  }
  const stream = new Blob(compressed).stream()
      .pipeThrough(new DecompressionStream("deflate"));
  const raw = new Uint8Array(await new Response(stream).arrayBuffer());

  const stride = width * channels;
  const rows = new Uint8Array(stride * height);
  const pixels = new Uint8ClampedArray(width * height * 4).fill(255);
  for (let y = 0; y < height; y++) {
    const filter = raw[y * (stride + 1)];
    for (let x = 0; x < stride; x++) {
      const at = y * stride + x;
      const left = x >= channels ? rows[at - channels] : 0;
      const up = y ? rows[at - stride] : 0;
      const upLeft = x >= channels && y ? rows[at - stride - channels] : 0;
      const paeth = () => {
        const estimate = left + up - upLeft;
        const distances = [left, up, upLeft].map(v => Math.abs(estimate - v));
        return [left, up, upLeft][distances.indexOf(Math.min(...distances))];
      };
      const prediction = [0, left, up, (left + up) >> 1][filter] ?? paeth();
      rows[at] = raw[y * (stride + 1) + 1 + x] + prediction;
    }
    for (let x = 0; x < width; x++) {
      pixels.set(rows.subarray(y * stride + x * channels,
                               y * stride + (x + 1) * channels),
                 (y * width + x) * 4);
    }
  }
  return pixels;
}

const decodeBlob = async blob =>
    decodePng(new Uint8Array(await blob.arrayBuffer()));
const decodeDataUrl = async url => decodeBlob(await (await fetch(url)).blob());
const toBlob = canvas => canvas.convertToBlob
    ? canvas.convertToBlob()
    : new Promise(resolve => canvas.toBlob(resolve));

// Canvas 2D --------------------------------------------------------------------

function drawScene(context) {
  const gradient = context.createLinearGradient(0, 0, WIDTH, HEIGHT);
  gradient.addColorStop(0, "#f60");
  gradient.addColorStop(0.5, "#069");
  gradient.addColorStop(1, "#6c3");
  context.fillStyle = gradient;
  context.fillRect(0, 0, WIDTH, HEIGHT);
  context.fillStyle = "#102030";
  context.font = "16px Arial";
  context.fillText("Cwm fjordbank glyphs vext quiz", 4, 24);
  context.globalCompositeOperation = "multiply";
  for (const [color, x] of [["#f2f", 150], ["#2ff", 180], ["#ff2", 210]]) {
    context.fillStyle = color;
    context.beginPath();
    context.arc(x, 36, 18, 0, Math.PI * 2);
    context.fill();
  }
}

const readPixels2d = (context, x = 0, y = 0, width = WIDTH, height = HEIGHT) =>
    context.getImageData(x, y, width, height).data;

// Reads the canvas in small pieces and puts them back together.
function readTiles(context) {
  const pixels = new Uint8ClampedArray(WIDTH * HEIGHT * 4);
  const size = 20;
  for (let top = 0; top < HEIGHT; top += size) {
    for (let left = 0; left < WIDTH; left += size) {
      const tile = readPixels2d(context, left, top, size, size);
      for (let row = 0; row < size; row++) {
        pixels.set(tile.subarray(row * size * 4, (row + 1) * size * 4),
                   ((top + row) * WIDTH + left) * 4);
      }
    }
  }
  return pixels;
}

// VideoFrame hands out canvas pixels without any canvas API.
async function readVideoFrame(canvas) {
  const frame = new VideoFrame(canvas, {timestamp: 0});
  const pixels = new Uint8ClampedArray(WIDTH * HEIGHT * 4);
  await frame.copyTo(pixels, {format: "RGBA"});
  frame.close();
  return pixels;
}

// Counts the bytes that differ from a canvas filled with one color. null leaves
// the canvas blank.
async function flatCanvasErrors(color) {
  const canvas = newCanvas(64, 64);
  const context = canvas.getContext("2d");
  if (color) {
    context.fillStyle = `rgb(${color})`;
    context.fillRect(0, 0, 64, 64);
  }
  const expected = color ? [...color, 255] : [0, 0, 0, 0];
  const reads = [readPixels2d(context, 0, 0, 64, 64)];
  if (color) {
    reads.push(await decodeBlob(await toBlob(canvas)));
  }
  return reads.reduce((errors, pixels) => errors + pixels.reduce(
      (sum, value, i) => sum + (value !== expected[i % 4]), 0), 0);
}

async function probeCanvas() {
  const canvas = newCanvas();
  const context = canvas.getContext("2d");
  drawScene(context);
  const pixels = readPixels2d(context);

  const secondCanvas = newCanvas();
  const secondContext = secondCanvas.getContext("2d");
  drawScene(secondContext);

  const paths = {
    getImageData: await hash(pixels),
    "toBlob/convertToBlob": await hash(await decodeBlob(await toBlob(canvas))),
  };
  if (self.VideoFrame) {  // Not in shared and service workers.
    paths.VideoFrame = await hash(await readVideoFrame(canvas));
  }
  if (canvas.toDataURL) {
    paths.toDataURL = await hash(await decodeDataUrl(canvas.toDataURL()));
  }
  return {
    paths,
    tiles: await hash(readTiles(context)),
    repeated: [await hash(readPixels2d(context)),
               await hash(readPixels2d(secondContext))],
    pixels: toBase64(pixels),
    flatErrors: {
      blank: await flatCanvasErrors(null),
      black: await flatCanvasErrors([0, 0, 0]),
      white: await flatCanvasErrors([255, 255, 255]),
      orange: await flatCanvasErrors([200, 100, 50]),
    },
  };
}

// WebGL ------------------------------------------------------------------------

function compile(gl, type, source) {
  const shader = gl.createShader(type);
  gl.shaderSource(shader, source);
  gl.compileShader(shader);
  return shader;
}

function readPixelsWebGl(gl, size) {
  const pixels = new Uint8Array(size * size * 4);
  gl.readPixels(0, 0, size, size, gl.RGBA, gl.UNSIGNED_BYTE, pixels);
  return pixels;
}

// Returns null where WebGL is unavailable.
async function probeWebGl() {
  const size = 64;
  const canvas = newCanvas(size, size);
  const gl = canvas.getContext("webgl", {preserveDrawingBuffer: true});
  if (!gl) {
    return null;
  }
  gl.clearColor(0.2, 0.4, 0.6, 1);
  gl.clear(gl.COLOR_BUFFER_BIT);
  const solidErrors = readPixelsWebGl(gl, size).reduce(
      (sum, value, i) => sum + (value !== [51, 102, 153, 255][i % 4]), 0);

  const program = gl.createProgram();
  gl.attachShader(program, compile(gl, gl.VERTEX_SHADER, `
      attribute vec2 position;
      varying vec2 place;
      void main() {
        place = position;
        gl_Position = vec4(position, 0.0, 1.0);
      }`));
  gl.attachShader(program, compile(gl, gl.FRAGMENT_SHADER, `
      precision highp float;
      varying vec2 place;
      void main() {
        gl_FragColor = vec4(abs(sin(place.x * 9.0)), abs(cos(place.y * 7.0)),
                            abs(place.x * place.y), 1.0);
      }`));
  gl.linkProgram(program);
  gl.useProgram(program);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  gl.bufferData(gl.ARRAY_BUFFER,
                new Float32Array([-0.9, -0.8, 0.95, -0.7, 0.1, 0.9]),
                gl.STATIC_DRAW);
  gl.enableVertexAttribArray(0);
  gl.bindAttribLocation(program, 0, "position");
  gl.vertexAttribPointer(0, 2, gl.FLOAT, false, 0, 0);
  gl.drawArrays(gl.TRIANGLES, 0, 3);

  // readPixels() starts at the bottom row, PNGs at the top.
  const upsideDown = readPixelsWebGl(gl, size);
  const pixels = new Uint8Array(upsideDown.length);
  for (let row = 0; row < size; row++) {
    pixels.set(upsideDown.subarray(row * size * 4, (row + 1) * size * 4),
               (size - 1 - row) * size * 4);
  }
  return {
    solidErrors,
    pixels: toBase64(pixels),
    repeated: [await hash(readPixelsWebGl(gl, size)), await hash(upsideDown)],
    paths: {
      readPixels: await hash(pixels),
      "toBlob/convertToBlob": await hash(await decodeBlob(await toBlob(canvas))),
    },
  };
}

// Audio (pages only: workers have no audio contexts) ----------------------------

async function renderAudio(withSound) {
  const context = new OfflineAudioContext(1, 5000, 44100);
  const analyser = context.createAnalyser();
  if (withSound) {
    const oscillator = context.createOscillator();
    oscillator.type = "triangle";
    oscillator.frequency.value = 10000;
    const compressor = context.createDynamicsCompressor();
    compressor.threshold.value = -50;
    compressor.knee.value = 40;
    compressor.ratio.value = 12;
    compressor.attack.value = 0;
    compressor.release.value = 0.25;
    oscillator.connect(compressor).connect(analyser).connect(context.destination);
    oscillator.start(0);
  } else {
    analyser.connect(context.destination);
  }
  const buffer = await context.startRendering();
  const copied = new Float32Array(buffer.length);
  buffer.copyFromChannel(copied, 0);
  const samples = buffer.getChannelData(0);
  const waveform = new Float32Array(analyser.fftSize);
  analyser.getFloatTimeDomainData(waveform);
  const spectrum = new Float32Array(analyser.frequencyBinCount);
  analyser.getFloatFrequencyData(spectrum);
  return {buffer, samples, copied, waveform, spectrum};
}

async function probeAudio() {
  const sound = await renderAudio(true);
  const again = await renderAudio(true);
  const silence = await renderAudio(false);
  return {
    paths: {
      getChannelData: await hash(sound.samples),
      copyFromChannel: await hash(sound.copied),
    },
    repeated: [await hash(sound.buffer.getChannelData(0)),
               await hash(again.samples)],
    waveformHash: await hash(sound.waveform),
    spectrumHash: await hash(sound.spectrum),
    samples: toBase64(sound.samples),
    waveform: toBase64(sound.waveform),
    silentErrors: [silence.samples, silence.copied, silence.waveform].reduce(
        (sum, samples) => sum + samples.filter(value => value !== 0).length, 0),
  };
}

// Fonts -------------------------------------------------------------------------

// The fonts among `names` that change the width of a piece of text.
function detectFonts(names, measureWidth) {
  // Two fonts that every Windows PC has. Not generic families such as serif: shared
  // workers don't know the browser's font settings.
  const fallbacks = ['"Courier New"', '"Times New Roman"'];
  const plain = fallbacks.map(measureWidth);
  if (plain.includes(0)) {
    throw new Error("text has no width, so fonts cannot be told apart");
  }
  return names.filter(name => fallbacks.some(
      (fallback, i) => measureWidth(`"${name}", ${fallback}`) !== plain[i]));
}

// The fonts among `names` that CSS can load with src: local().
async function detectLocalFonts(names) {
  const loads = await Promise.allSettled(names.map(
      (name, i) => new FontFace(`local${i}`, `local("${name}")`).load()));
  return names.filter((name, i) => loads[i].status === "fulfilled");
}

async function probeFonts(names) {
  const text = "mmmmmmmmmmlli 0123456789";
  const context = newCanvas(1, 1).getContext("2d");
  const fonts = {
    measureText: detectFonts(names, family => {
      context.font = `72px ${family}`;
      return context.measureText(text).width;
    }),
    local: await detectLocalFonts(names),
  };
  if (self.document) {
    const span = document.createElement("span");
    span.textContent = text;
    span.style.cssText = "font-size: 72px; position: absolute; white-space: pre";
    document.body.append(span);
    fonts.layout = detectFonts(names, family => {
      span.style.fontFamily = family;
      return span.getBoundingClientRect().width;
    });
    span.remove();
  }
  return fonts;
}

// Values and functions ------------------------------------------------------------

// How each function or getter a protection might replace looks to a script that
// checks for tampering.
function describeFunctions() {
  const members = {
    CanvasRenderingContext2D: ["getImageData", "measureText"],
    OffscreenCanvasRenderingContext2D: ["getImageData", "measureText"],
    HTMLCanvasElement: ["toDataURL", "toBlob", "getContext"],
    OffscreenCanvas: ["convertToBlob", "getContext"],
    WebGLRenderingContext: ["readPixels", "getParameter"],
    WebGL2RenderingContext: ["readPixels", "getParameter"],
    AudioBuffer: ["getChannelData", "copyFromChannel"],
    AnalyserNode: ["getFloatFrequencyData", "getByteTimeDomainData"],
    Navigator: ["hardwareConcurrency", "deviceMemory", "userAgent", "plugins"],
    WorkerNavigator: ["hardwareConcurrency", "deviceMemory", "userAgent"],
  };
  const result = {};
  for (const [type, names] of Object.entries(members)) {
    for (const name of names) {
      const prototype = self[type]?.prototype;
      const descriptor = prototype &&
          findDescriptor(prototype, name);
      if (!descriptor) {
        continue;
      }
      const code = descriptor.get ?? descriptor.value;
      result[`${type}.${name}`] = [
        Function.prototype.toString.call(code), code.name, code.length,
        Object.getOwnPropertyNames(code).join(), descriptor.enumerable,
        descriptor.configurable, throwsOnWrongReceiver(code),
      ].join(" | ");
    }
  }
  result["navigator's own properties"] =
      Object.getOwnPropertyNames(navigator).join();
  return result;
}

function findDescriptor(prototype, name) {
  for (let object = prototype; object; object = Object.getPrototypeOf(object)) {
    const descriptor = Object.getOwnPropertyDescriptor(object, name);
    if (descriptor) {
      return descriptor;
    }
  }
}

function throwsOnWrongReceiver(code) {
  try {
    code.call({});
    return "no error";
  } catch (error) {
    return `${error.name}: ${error.message}`;
  }
}

async function probeIdentity() {
  const {userAgentData} = navigator;
  return {
    userAgent: navigator.userAgent,
    appVersion: navigator.appVersion,
    platform: navigator.platform,
    vendor: navigator.vendor,
    languages: navigator.languages.join(),
    clientHints: userAgentData && await userAgentData.getHighEntropyValues([
      "architecture", "bitness", "formFactors", "fullVersionList", "model",
      "platformVersion", "wow64",
    ]),
  };
}

// What `view`, a window, says about the screen and touch support.
function describeDevice(view) {
  const matches = (query) => view.matchMedia(query).matches;
  return {
    colorDepth: view.screen.colorDepth,
    pixelDepth: view.screen.pixelDepth,
    bitsPerColor: [8, 10].find((bits) => matches(`(color: ${bits})`)) ?? null,
    wideGamut: matches("(color-gamut: p3)"),
    hdr: matches("(dynamic-range: high)"),
    touchPoints: view.navigator.maxTouchPoints,
    touchHandlers: "ontouchstart" in view,
    touchPointer: matches("(any-pointer: coarse)"),
    mousePointer: matches("(pointer: fine)"),
  };
}

// Style sheets evaluate media queries on their own.
function describeDeviceInStyles() {
  const style = document.createElement("style");
  style.textContent = `
      #device-probe { width: 1px; height: 1px; order: 1; }
      @media (dynamic-range: high) { #device-probe { width: 2px; } }
      @media (color-gamut: p3) { #device-probe { height: 2px; } }
      @media (any-pointer: coarse) { #device-probe { order: 2; } }`;
  const element = document.createElement("div");
  element.id = "device-probe";
  document.documentElement.append(style, element);
  const {width, height, order} = getComputedStyle(element);
  element.remove();
  style.remove();
  return {hdr: width === "2px", wideGamut: height === "2px",
    touchPointer: order === "2"};
}

function probeDevice() {
  if (!self.document) {
    return null;
  }
  // Scripts compare the page with a new frame, which they can use right away.
  const frame = document.createElement("iframe");
  document.documentElement.append(frame);
  const blankFrame = describeDevice(frame.contentWindow);
  frame.remove();
  return {page: describeDevice(self), styles: describeDeviceInStyles(), blankFrame};
}

function graphicsCard() {
  const gl = newCanvas(1, 1).getContext("webgl");
  const info = gl?.getExtension("WEBGL_debug_renderer_info");
  return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : null;
}

// `fonts` are the font names to look for.
async function probe(fonts) {
  return {
    canvas: await probeCanvas(),
    webgl: await probeWebGl(),
    audio: self.OfflineAudioContext ? await probeAudio() : null,
    hardwareConcurrency: navigator.hardwareConcurrency,
    deviceMemory: navigator.deviceMemory,
    cpuPerformance: navigator.cpuPerformance ?? null,
    device: probeDevice(),
    graphicsCard: graphicsCard(),
    fonts: await probeFonts(fonts),
    functions: describeFunctions(),
    identity: await probeIdentity(),
  };
}
