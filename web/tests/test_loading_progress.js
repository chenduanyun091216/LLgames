const assert = require('assert');
const fs = require('fs');
const vm = require('vm');

const progress = {value: 0};
const status = {};
const percent = {};
const nativeProgress = {value: 0, max: 100, hasAttribute: () => true};
const loading = {querySelector: selector => ({progress, '.loading-status': status, '.loading-percent': percent})[selector]};
const box = {textContent: '', dataset: {}, addEventListener() {}, setAttribute() {}};
const button = {addEventListener() {}, toggleAttribute(name, value) { this[name] = value; },
    style: {setProperty(name, value) { this[name] = value; }}};
const choices = [{value: '1.5', checked: true}, {value: '2'}];
const qualityHandlers = {};
const quality = {
    style: {setProperty(name, value) { this[name] = value; }},
    querySelectorAll: () => choices,
    addEventListener: (event, handler) => { qualityHandlers[event] = handler; },
};
const storage = new Map([['ttgames-render-density', '1']]);
const cleared = [];
const drawnText = [];
const context2d = {
    setTransform() {},
    clearRect(...rect) { cleared.push(rect); },
    fillText(...args) { drawnText.push(args); },
    measureText(value) {
        const size = Number(this.font.match(/ ([\d.]+)px/)[1]);
        return {width: value.length * size, actualBoundingBoxAscent: size * .8, actualBoundingBoxDescent: size * .2};
    },
};
const canvas = {clientWidth: 480, clientHeight: 850, style: {}, getContext: () => context2d};
const gameCanvas = {width: 971, height: 448, setAttribute(name, value) { this[name] = value; }};
const startupArt = {hidden: false};
const offlineStatus = {};
const version = {hidden: true, textContent: 'Web test-build'};
const workerEvents = {};
const worker = {state: 'installing', addEventListener: (event, callback) => { workerEvents[event] = callback; }};
const elements = {infobox: box, 'ttgames-loading': loading, progress: nativeProgress, canvas: gameCanvas,
    'ttgames-fullscreen': button, 'ttgames-ui': canvas, 'ttgames-quality': quality,
    'ttgames-offline': offlineStatus, 'ttgames-version': version, 'ttgames-startup-art': startupArt};
const observers = [];
const windowEvents = {};
const documentEvents = {};
const refreshCallbacks = [];
let cacheRegistrations = 0;
const viewportEvents = {};
const viewport = {offsetLeft: 0, offsetTop: 0, width: 390, height: 780,
    addEventListener: (event, handler) => { viewportEvents[event] = handler; }};
const viewportStyle = {setProperty(name, value) { this[name] = value; }};
const root = {style: viewportStyle, toggleAttribute(name, value) { this[name] = value; }};

const context = {window: {visualViewport: viewport, isSecureContext: true, localStorage: {getItem: key => storage.get(key),
    setItem: (key, value) => storage.set(key, value)},
    addEventListener: (event, handler) => { windowEvents[event] = handler; }},
    navigator: {serviceWorker: {register: async () => {
        cacheRegistrations++;
        return {installing: worker};
    }}}, console,
    requestAnimationFrame: fn => refreshCallbacks.push(fn),
    document: {getElementById: id => elements[id], documentElement: root,
        addEventListener: (event, handler) => { documentEvents[event] = handler; }},
    MutationObserver: class { constructor(fn) { this.callback = fn; observers.push(this); } observe() {} }};
vm.runInNewContext(fs.readFileSync('web/shell.js', 'utf8'), context);
assert.strictEqual(viewportStyle['--loading-center-x'], '195px');
Object.assign(viewport, {width: 600, height: 270, offsetLeft: 32, offsetTop: 18});
viewportEvents.resize();
assert.strictEqual(viewportStyle['--loading-center-x'], '332px');
assert.strictEqual(viewportStyle['--loading-center-y'], '153px');
assert.strictEqual(viewportStyle['--loading-visible-width'], '600px');
assert.strictEqual(viewportStyle['--game-viewport-left'], '32px');
assert.strictEqual(viewportStyle['--game-viewport-top'], '18px');
assert.strictEqual(viewportStyle['--game-viewport-right'], '632px');
assert.strictEqual(viewportStyle['--game-viewport-bottom'], '288px');
viewport.offsetLeft = 0;
viewportEvents.scroll();
assert.strictEqual(viewportStyle['--loading-center-x'], '300px');
const touch = identifier => ({identifier});
windowEvents.touchstart({touches: [touch(7), touch(8)]});
assert(context.window.ttgamesTouchActive(7));
windowEvents.touchend({touches: [touch(8)]});
assert(!context.window.ttgamesTouchActive(7));
assert(context.window.ttgamesTouchActive(8));
windowEvents.touchcancel({touches: []});
assert(!context.window.ttgamesTouchActive(8));
windowEvents.touchstart({touches: [touch(9)]});
windowEvents.blur();
assert(!context.window.ttgamesTouchActive(9));
windowEvents.touchstart({touches: [touch(10)]});
context.document.hidden = true;
documentEvents.visibilitychange();
assert(!context.window.ttgamesTouchActive(10));
assert.strictEqual(context.window.ttgamesRenderDensity, 1.5);
qualityHandlers.change({target: choices[1]});
assert.strictEqual(context.window.ttgamesRenderDensity, 2);
assert.strictEqual(storage.get('ttgames-render-density'), '2');
function tick(time) {
    for (const fn of refreshCallbacks.splice(0)) fn(time);
}
nativeProgress.value = 50;
observers[0].callback();
tick(0); tick(100);
assert(progress.value > 0 && progress.value < 15);
assert.strictEqual(percent.textContent, `约 ${Math.floor(progress.value)}%`);
const before = progress.value;
context.window.ttgamesLoadStage(1);
tick(200);
assert(progress.value > before && progress.value < 35);
context.window.ttgamesLoadStage(3);
for (let time = 300; time <= 60000; time += 100) tick(time);
assert(progress.value < 100);
box.textContent = 'Ready to start ! Please click/touch page';
observers[1].callback();
tick(60100);
assert.strictEqual(refreshCallbacks.length, 0);
assert.strictEqual(progress.value, 100);
assert.strictEqual(percent.textContent, '100%');
assert.strictEqual(box.dataset.ready, '');
assert.notStrictEqual(loading.hidden, true);
assert.strictEqual(startupArt.hidden, false);
assert.strictEqual(gameCanvas['data-game-ready'], undefined);
const label = JSON.stringify([['00:30', 10, 'number', [255, 255, 255], 17, 97, 65, 13, 'left']]);
assert.strictEqual(version.hidden, true);
context.window.ttgamesDrawUI('[]', 480, 850, false, false, '', true);
assert.strictEqual(gameCanvas['data-game-ready'], '');
assert.strictEqual(startupArt.hidden, true);
assert.strictEqual(version.hidden, false);
context.window.ttgamesDrawUI(label, 480, 850, true, false);
assert.match(context2d.font, /^600 10px "TTgames Numbers"/);
assert.strictEqual(version.hidden, true);
assert.strictEqual(quality.hidden, true);
context.window.ttgamesDrawUI(label, 480, 850, true, false, '', false, 0, 0, 0, 0, 420, 68, 52);
assert.strictEqual(button['data-evacuation'], true);
assert.strictEqual(button.style['--evacuation-x'], 420 / 480);
assert.strictEqual(button.style['--evacuation-y'], 68 / 850);
assert.strictEqual(button.style['--evacuation-size'], 52 / 480);
assert.strictEqual(root['data-evacuation-ui'], true);
context.window.ttgamesDrawUI(label, 480, 850, false, true, '', false, 89, 462, 361, 42, 0, 0, 0, true);
assert.strictEqual(button['data-evacuation'], false);
assert.strictEqual(root['data-evacuation-ui'], true);
assert.strictEqual(quality.hidden, false);
assert.strictEqual(loading.hidden, true);
viewport.offsetTop = 22;
viewportEvents.scroll();
assert.strictEqual(viewportStyle['--game-viewport-top'], '22px');
context.window.ttgamesDrawUI('[]', 480, 850, false, false);
assert.strictEqual(root['data-evacuation-ui'], false);
assert.strictEqual(quality.hidden, true);
assert.deepStrictEqual(cleared, [[0, 0, 480, 850], [13, 93, 73, 21]]);
assert.strictEqual(quality.style['--quality-top'], '462px');
assert.strictEqual(quality.style['--quality-width'], '361px');
const longLabel = JSON.stringify([['暂停菜单', 20, 'bold', [255, 255, 255], 100, 100, 60, 25, 'center']]);
context.window.ttgamesDrawUI(longLabel, 480, 850, false, false);
assert.match(context2d.font, /^700 15px /);
assert.strictEqual(drawnText.at(-1).length, 3);
context.window.devicePixelRatio = 2;
windowEvents.resize();
assert.strictEqual(canvas.width, 960);
assert.strictEqual(canvas.height, 1700);
delete context.window.devicePixelRatio;
canvas.clientWidth = 844;
canvas.clientHeight = 390;
context.window.ttgamesDrawUI('[]', 960, 444, false, true, '', false, 329, 255, 361, 42);
assert.strictEqual(quality.style['--quality-left'], `${329 * (844 / 960)}px`);
assert.strictEqual(quality.style['--quality-height'], `${42 * (390 / 444)}px`);
context.window.ttgamesDrawUI('[]', 960, 444, false, false, 'opening');
assert.strictEqual(canvas.style.opacity, '0');
assert.strictEqual(canvas.style.transition, '');
context.window.ttgamesDrawUI('[]', 960, 444, false, false, 'ending');
assert.strictEqual(canvas.style.transition, 'opacity 460ms ease-out');
context.window.ttgamesDrawUI('[]', 960, 444, false, false);
assert.strictEqual(canvas.style.opacity, '1');

assert.match(offlineStatus.textContent, /正在自动保存/);
setImmediate(() => {
    worker.state = 'redundant';
    workerEvents.statechange();
    assert.match(offlineStatus.textContent, /保存失败/);
});

// The native app uses bundled assets and starts without a room server.
context.window.Capacitor = {isNativePlatform: () => true};
vm.runInNewContext(fs.readFileSync('web/shell.js', 'utf8'), context);
context.window.ttgamesDrawUI('[]', 480, 850, false, false);
vm.runInNewContext(fs.readFileSync('online/web/integrated.js', 'utf8'), context);
assert.strictEqual(cacheRegistrations, 1);
assert.strictEqual(context.window.ttgamesLAN, undefined);
delete context.window.Capacitor;

// Direct play skips the offline cache even on a trustworthy localhost origin.
context.window.location = {search: '?room=1234&direct=1'};
box.textContent = 'Ready to start ! Please click/touch page';
vm.runInNewContext(fs.readFileSync('web/shell.js', 'utf8'), context);
assert.strictEqual(cacheRegistrations, 1);

// The meter samples submitted frames using their timestamps.
let frameTime = 0;
const frameStats = {style: {}};
context.window.location = {search: '?perf=1'};
context.performance = {now: () => frameTime};
context.document.createElement = () => frameStats;
context.document.body = {append() {}};
context.document.hidden = false;
vm.runInNewContext(fs.readFileSync('web/shell.js', 'utf8'), context);
context.window.ttgamesDrawUI('[]', 480, 850, true, false);
assert.strictEqual(cacheRegistrations, 1);
function record(time, mode, resized = false) {
    frameTime = time;
    context.window.ttgamesRecordFrame(mode, resized);
}
for (let i = 0; i <= 60; i++) {
    tick(i * 1000 / 60);
    record(i * 1000 / 60, 'single');
}
assert.match(frameStats.textContent, /单人 · 60 FPS · 浏览器 rAF 60 Hz/);
assert.strictEqual(refreshCallbacks.length, 1);
assert.match(frameStats.textContent, /Web test-build/);
assert.match(frameStats.textContent, /P95 16.7 \/ 最大 16.7 ms · >50ms 0/);
record(1100, 'single');
for (let i = 1; i <= 54; i++) {
    record(1100 + i * 1000 / 60, 'single');
}
assert.match(frameStats.textContent, /最大 100.0 ms · >50ms 1/);
context.document.hidden = true;
documentEvents.visibilitychange();
record(10000, 'lan');
context.document.hidden = false;
documentEvents.visibilitychange();
for (let i = 0; i <= 60; i++) {
    tick(10000 + i * 1000 / 60);
    record(10000 + i * 1000 / 60, 'lan');
}
assert.match(frameStats.textContent, /联机 · 60 FPS · 浏览器 rAF 60 Hz/);
assert.match(frameStats.textContent, />50ms 0/);
record(14000, 'lan', true);
assert.strictEqual(frameStats.textContent, '');
for (let i = 1; i <= 60; i++) {
    const time = 14000 + i * 1000 / 60;
    tick(time);
    if (i % 2 === 0) record(time, 'lan');
}
assert.match(frameStats.textContent, /联机 · 30 FPS · 浏览器 rAF 60 Hz/);
assert.match(frameStats.textContent, />50ms 0/);
assert.strictEqual(refreshCallbacks.length, 1);

// The scene spans the viewport while safe-area bounds are sent to the controls.
let insetCallback;
context.ResizeObserver = class { constructor(fn) { insetCallback = fn; } observe() {} };
const gameBounds = {left: 0, right: 844, top: 0, bottom: 390};
let safeBounds = {left: 20, right: 824, top: 0, bottom: 370};
Object.assign(canvas, {clientWidth: 844, clientHeight: 390});
canvas.getBoundingClientRect = () => gameBounds;
context.navigator.platform = 'MacIntel';
context.navigator.maxTouchPoints = 5;
gameCanvas.style = {setProperty(key, value) { this[key] = value; }};
gameCanvas.toggleAttribute = (key, enabled) => gameCanvas[key] = enabled;
elements['ttgames-safe-area'] = {getBoundingClientRect: () => safeBounds};
vm.runInNewContext(fs.readFileSync('web/shell.js', 'utf8'), context);
context.window.ttgamesSetSceneSize(640, 320, 960, 480);
assert.strictEqual(gameCanvas['data-scene-crop'], true);
assert.strictEqual(gameCanvas.style['--scene-scale-x'], 1.5);
assert.strictEqual(context.window.ttgamesViewportWidth, 844);
assert.strictEqual(context.window.ttgamesViewportHeight, 390);
assert.strictEqual(context.window.ttgamesSafeArea, '20,0,20,20');
context.window.ttgamesSetSceneSize(960, 480, 960, 480);
assert.strictEqual(gameCanvas['data-scene-crop'], false);
safeBounds = gameBounds;
insetCallback();
assert.strictEqual(context.window.ttgamesSafeArea, '0,0,0,0');
