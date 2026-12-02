const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const first = 'https://192.168.1.42:8001/?room=0042&app_port=50123';
const tick = () => new Promise(setImmediate);

function installedApp() {
    const events = {}, connections = [], sent = [], posts = [], timers = [];
    const data = new Map();
    const field = {focus() {}};
    const dialog = {
        querySelector: () => field, addEventListener: (type, fn) => events[type] = fn, setAttribute() {}, showModal() {},
    };
    const window = {Capacitor: {isNativePlatform: () => true, Plugins: {
        TTGamesLAN: {
            addListener(_, callback) { events.socket = callback; return {remove() {}}; },
            async connect(request) { connections.push(request); events.socket({...request, kind: 'open'}); },
            async send(request) { sent.push(JSON.parse(request.data)); },
            async close() {},
        },
        CapacitorHttp: {async post(request) { posts.push(request); return {status: 200}; }},
    }}};
    const context = vm.createContext({
        window, URL, location: new URL('https://localhost/'), crypto, performance,
        document: {createElement: () => dialog, body: {append() {}}},
        sessionStorage: {getItem: key => data.get(key), setItem: (key, value) => data.set(key, value), removeItem: key => data.delete(key)},
        fetch: () => assert.fail('Packaged app must not fetch a room server on startup'),
        setTimeout: callback => timers.push(callback),
    });
    vm.runInContext(fs.readFileSync('online/web/bridge.js', 'utf8'), context);
    context.LLBridge = window.LLBridge;
    for (const source of ['app_lan.js', 'integrated.js']) {
        vm.runInContext(fs.readFileSync('online/web/' + source, 'utf8'), context);
    }
    return {transport: window.ttgamesLAN, events, connections, sent, posts, timers, field, dialog};
}

test('installed app starts offline and uses its native connection for the supplied LAN invitation', async () => {
    const {transport, events, connections, sent, dialog, field} = installedApp();
    assert.equal(transport.joinOnly, true);
    assert.equal(transport.resumeCode, '');
    assert.equal(connections.length, 0);
    transport.promptJoin();
    field.value = first;
    dialog.returnValue = 'join';
    events.close();
    await tick();
    assert.equal(transport.joinResult, 'join');
    assert.equal(connections[0].url, 'ws://192.168.1.42:50123/ws');
    assert.deepEqual(sent[0], {type: 'hello', version: 2, code: '0042', extra_modes: {run_gun_loadouts2: 1}});
    assert.equal(transport.code, '0042');
});

test('native reconnect preserves the room token and normal leave uses the same host', async () => {
    const {transport, events, connections, sent, posts, timers} = installedApp();
    await transport.begin('join', first);
    await tick();
    const welcome = {type: 'welcome', room_id: 'match', slot: 2, token: 'guest'};
    events.socket({id: connections[0].id, kind: 'message', data: JSON.stringify(welcome)});
    events.socket({id: connections[0].id, kind: 'close', code: 1006});
    timers.shift()();
    await tick();
    assert.equal(sent.findLast(message => message.type === 'hello').token, 'guest');
    assert.equal(transport.code, '0042');
    events.socket({id: connections[1].id, kind: 'message', data: JSON.stringify(welcome)});
    await transport.leave();
    assert.equal(posts[0].url, 'http://192.168.1.42:50123/rooms/leave');
    assert.equal(posts[0].data.token, 'guest');
    assert.equal(transport.leaveResult, true);
    await transport.begin('join', '0042');
    await tick();
    assert.equal(connections[2].url, connections[0].url);
    assert.equal(sent.at(-1).code, '0042');
    assert.equal(sent.at(-1).token, undefined);
});

test('entering the room code retries once when the old seat has expired', async () => {
    const {transport, events, connections, sent, timers} = installedApp();
    await transport.begin('join', first);
    await tick();
    const message = (connection, data) => events.socket({
        id: connections[connection].id, kind: 'message', data: JSON.stringify(data),
    });
    message(0, {type: 'welcome', room_id: 'match', slot: 2, token: 'expired'});
    message(0, {type: 'state', version: 2, match_id: 'game'});
    events.socket({id: connections[0].id, kind: 'close', code: 1006});
    timers.shift()();
    await tick();
    message(1, {type: 'error', error: 'invalid_reconnect_token'});
    assert.equal(transport.ended, true);
    assert.equal(transport.error, 'invalid_reconnect_token');

    await transport.begin('join', '0042');
    await tick();
    assert.equal(sent.at(-1).token, 'expired');
    message(2, {type: 'error', error: 'invalid_reconnect_token'});
    await tick();
    assert.equal(connections[3].url, connections[0].url);
    assert.equal(sent.at(-1).code, '0042');
    assert.equal(sent.at(-1).token, undefined);
    message(3, {type: 'error', error: 'room_full'});
    await tick();
    assert.equal(connections.length, 4);
    assert.equal(transport.error, 'room_full');
});

test('app rejects public addresses, links missing the app port, and the bare room code', async () => {
    const {transport, connections} = installedApp();
    await transport.begin('join', first.replace('192.168.1.42', 'example.com'));
    assert.match(transport.error, /同一 Wi-Fi/);
    await transport.begin('join', first.replace('&app_port=50123', ''));
    assert.match(transport.error, /更新游戏/);
    await transport.begin('join', '0042');
    assert.match(transport.error, /完整邀请链接/);
    assert.equal(connections.length, 0);
});
