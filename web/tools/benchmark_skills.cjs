// node web/tools/benchmark_skills.cjs build/web-offline [--cpu 3] [--chrome PATH]
// Requires Node 18+, local Chrome and the optional Playwright development package.
const assert = require('node:assert/strict');
const fs = require('node:fs/promises');
const http = require('node:http');
const path = require('node:path');
const {parseArgs} = require('node:util');

// Run against the Python modules mounted from the supplied build. Only this test
// process supplies a fixture; no build or runtime files are rewritten.
const fixture = `
import platform, random
from game_core import config, sounds
from game_core.game import Game, GameState
from online.client.integrated import LAN

bench = platform.window.ttgamesBenchmark
lan_frame, handle, update = LAN.frame, Game.handle_events, Game.update
started, step, boss_started = False, 0, False
casts = {65: ('fire', 'fire_wall', 'fire_walls'), 70: ('fire', 'fireball', 'skill_projectiles'),
         130: ('ice', 'ice_floor', 'ice_floors'), 135: ('ice', 'ice_balls', 'skill_projectiles'),
         180: ('radiation', 'magnetic_storm', 'magnetic_storms'),
         185: ('radiation', 'radiation_laser', 'radiation_lasers'),
         205: ('radiation', 'dart_shield', 'dart_shields'), 225: ('radiation', 'whip', 'radiation_lasers')}

def mark(name):
    bench.mark(name, *config.VIEW_SIZE)

def check(ok, message):
    if not ok:
        bench.error = message
        raise AssertionError(message)

def home(self, game, *args):
    if self.page == 'home' and bench.start:
        self.page = 'single'
    return lan_frame(self, game, *args)

def events(self, items):
    global started
    if not started and bench.start:
        started = True
        random.seed(767)
        self._start_game('medium', start_level=5)
        self.player.owned_characters[:] = ['fire', 'ice', 'radiation']
        self.spawn_interval, self.last_spawn_time = 9999999, config.game_ticks()
        self.player_hp = self.max_player_hp = 100
        for i in range(12):
            self._spawn_campaign_enemy()
            enemy = self.enemies[-1]
            enemy.x, enemy.y = 260 + i % 6 * 87, 92 + i // 6 * (config.GAME_AREA_BOTTOM - 225)
            enemy.speed, enemy.max_hp, enemy.attack_interval = .1, 140, 9999999
        check(len(self.enemies) == 12, 'Expected 12 enemies in level 5')
        mark('intro5')
    return handle(self, items)

def battle(self):
    global step, boss_started
    if not started:
        return update(self)
    step += 1
    if step in casts:
        character, skill, collection = casts[step]
        if step == 65:
            mark('skills')
        if self.player.character != character:
            check(self.try_switch_character(character), 'Could not equip ' + character)
        effects = getattr(self, collection)
        count = len(effects)
        if skill == 'whip':
            check(count == 1, 'Expected one active laser to whip')
            self._activate_radiation_laser()
            check(effects[0].last_whip_time == config.game_ticks(), 'Laser whip failed')
        else:
            if skill == 'radiation_laser':
                self._activate_radiation_laser()
            elif skill == 'dart_shield':
                self._activate_dart_shield(self.player)
            else:
                ability = next(s for s in config.CHARACTER_DEFS[character].skills if s.skill_type == skill)
                self._activate_skill(ability)
            check(len(effects) > count, 'No effect spawned for ' + skill)
        mark(skill)
    if step == 295:
        mark('clear5')
        self._level_complete()
    previous = self.current_level
    update(self)
    if self.current_level != previous:
        check(self.current_level == 6, 'Expected transition to level 6')
        mark('intro6')
    if not boss_started and self.current_level == 6 and self.state == GameState.BOSS_FIGHT:
        boss_started = True
        mark('boss6')
        audio = sounds.make_sound('laser')
        bench.laserSeconds = audio.get_length() if audio is not None else 0

LAN.frame, Game.handle_events, Game.update = home, events, battle
`;

function collectFrames() {
    const bench = window.ttgamesBenchmark = {marks: {}, frames: [], start: false, error: ''};
    bench.mark = (name, width, height) => {
        bench.marks[name] = {at: performance.now(), size: [width, height]};
    };
    let wrapped;
    Object.defineProperty(window, 'ttgamesRecordFrame', {
        get: () => wrapped,
        set(original) {
            wrapped = (...args) => {
                if (bench.start) bench.frames.push(performance.now());
                original(...args);
            };
        },
    });
}

function stats(frames, start, end) {
    const times = frames.slice(1).flatMap((t, i) => t >= start && t <= end ? [t - frames[i]] : []);
    if (!times.length) return {frames: 0, meanMs: null, p95Ms: null, maxMs: null, over33ms: 0, over50ms: 0};
    times.sort((a, b) => a - b);
    const round = x => Number(x.toFixed(2));
    return {frames: times.length, meanMs: round(times.reduce((a, b) => a + b, 0) / times.length),
        p95Ms: round(times[Math.ceil(times.length * .95) - 1]), maxMs: round(times.at(-1)),
        over33ms: times.filter(t => t > 33.4).length, over50ms: times.filter(t => t > 50).length};
}

async function run() {
    const {values, positionals} = parseArgs({allowPositionals: true, options: {
        cpu: {type: 'string', default: '3'}, chrome: {type: 'string'},
    }});
    assert.equal(positionals.length, 1, 'Pass the built Web directory, e.g. build/web-offline');
    const cpu = Number(values.cpu);
    assert.ok(Number.isFinite(cpu) && cpu >= 1, '--cpu must be at least 1');
    const {chromium} = require('playwright');
    const root = await fs.realpath(positionals[0]);
    const html = await fs.readFile(path.join(root, 'index.html'), 'utf8');
    const anchor = '    await shell.source(main, callback=ui_callback)';
    assert.equal(html.split(anchor).length, 2, 'Pygbag bootstrap changed or wrong Web build');
    const injected = html.replace(anchor,
        `    exec(__import__('base64').b64decode('${Buffer.from(fixture).toString('base64')}'), {})\n${anchor}`);
    const types = {'.js': 'application/javascript', '.wasm': 'application/wasm', '.css': 'text/css',
        '.html': 'text/html; charset=utf-8', '.json': 'application/json', '.jpg': 'image/jpeg', '.png': 'image/png'};
    const server = http.createServer(async (req, res) => {
        try {
            const pathname = decodeURIComponent(new URL(req.url, 'http://localhost').pathname);
            const file = path.resolve(root, '.' + pathname);
            const relative = path.relative(root, file);
            if (relative.startsWith('..') || path.isAbsolute(relative)) throw new Error('Path outside Web build');
            const entry = pathname === '/';
            const body = entry ? Buffer.from(injected) : await fs.readFile(file);
            res.writeHead(200, {'Content-Type': types[entry ? '.html' : path.extname(file)] || 'application/octet-stream',
                'Content-Length': body.length}).end(body);
        } catch {
            res.writeHead(404).end();
        }
    });
    let browser;
    try {
        await new Promise((resolve, reject) => server.once('error', reject).listen(0, '127.0.0.1', resolve));
        browser = await chromium.launch(values.chrome ? {executablePath: values.chrome} : {channel: 'chrome'});
        const page = await browser.newPage({viewport: {width: 844, height: 390}, deviceScaleFactor: 2,
            isMobile: true, hasTouch: true, serviceWorkers: 'block'});
        page.on('pageerror', error => console.error(error.message));
        page.on('console', msg => { if (/Traceback|AssertionError/.test(msg.text())) console.error(msg.text()); });
        await page.addInitScript(collectFrames);
        await page.goto(`http://127.0.0.1:${server.address().port}/?perf=1`, {waitUntil: 'domcontentloaded'});
        await page.waitForSelector('#infobox[data-ready], #canvas[data-game-ready]', {timeout: 90000});
        if (await page.locator('#infobox[data-ready]').isVisible()) await page.locator('#infobox').tap();
        await page.waitForSelector('#canvas[data-game-ready]', {timeout: 30000});
        const cdp = await page.context().newCDPSession(page);
        await cdp.send('Emulation.setCPUThrottlingRate', {rate: cpu});
        await page.evaluate(() => { window.ttgamesBenchmark.start = true; });
        await page.waitForFunction(() => {
            const {error, frames, marks} = window.ttgamesBenchmark;
            return error || frames.at(-1) >= Math.max(marks.boss6?.at + 200, marks.intro6?.at + 480);
        }, undefined, {timeout: 90000});
        const {frames, marks, error, laserSeconds, viewport} = await page.evaluate(() => {
            const {frames, marks, error, laserSeconds} = window.ttgamesBenchmark;
            return {frames, marks, error, laserSeconds, viewport: [window.ttgamesViewportWidth, window.ttgamesViewportHeight]};
        });
        assert.ok(!error, error);
        assert.deepEqual(viewport, [844, 390]);
        assert.deepEqual(Object.keys(marks), ['intro5', 'skills', 'fire_wall', 'fireball', 'ice_floor', 'ice_balls',
            'magnetic_storm', 'radiation_laser', 'dart_shield', 'whip', 'clear5', 'intro6', 'boss6']);
        const at = name => marks[name].at;
        const skills = stats(frames, at('skills'), at('clear5'));
        assert.ok(skills.frames > 0, 'No presented frames during the skill sequence');
        assert.ok(Number.isFinite(laserSeconds), 'Missing laser audio measurement');
        console.log(JSON.stringify({build: path.basename(root), archive: html.match(/ttgames-[\da-f]+\.tar\.gz/)?.[0],
            chrome: browser.version(), cpu, viewport, pixelsAtFirstCast: marks.skills.size, pixelsAtClear: marks.clear5.size,
            verifiedCasts: 8, laserSeconds, laserDurationValid: Math.abs(laserSeconds - .24) < .01,
            skills, fade: stats(frames, at('clear5'), at('intro6') + 480),
            first100msOfLevel6: stats(frames, at('intro6'), at('intro6') + 100),
            firstPresentedAfterLevel6Ms: Number((frames.find(t => t >= at('intro6')) - at('intro6')).toFixed(2)),
            level6Boss: stats(frames, at('boss6') - 120, at('boss6') + 120)}, null, 2));
    } finally {
        try {
            await browser?.close();
        } finally {
            await new Promise(resolve => {
                server.close(resolve);
                server.closeAllConnections();
            });
        }
    }
}

run().catch(error => { console.error(error); process.exitCode = 1; });
