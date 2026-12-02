/* The game owns rendering and input. JavaScript owns browser network/storage APIs. */
(() => {
    const app = window.ttgamesAppLAN;
    if (window.Capacitor?.isNativePlatform?.() && !app) return;
    const page = new URL(location.href);
    const params = page.searchParams;
    const invite = app ? '' : params.get('room') || '';
    const directInvite = params.get('direct') === '1' && /^[0-9]{4}$/.test(invite);
    let resumeCode = '';
    if (!app) {
        try { resumeCode = sessionStorage.getItem('ttgames-lan-active') || ''; } catch (_) {}
    }
    if (invite && invite !== resumeCode) resumeCode = '';
    const transport = window.ttgamesLAN = {
        address: app ? '' : location.origin, entryUrl: app ? '' : location.origin + '/', entryQr: '',
        joinOnly: Boolean(app),
        invite, resumeCode: directInvite ? invite : resumeCode,
        requestedMode: !invite && !resumeCode && params.get('mode') === 'run_gun' ? 'run_gun' : '',
        error: '', leaveResult: false, joinResult: '',
        get code() { return bridge.code; },
        state: '', stateRevision: 0, slot: 0, ended: false, ready: false, createId: '', leaveId: '',
        lastSnapshotAt: null, maxSnapshotGap: 0,
        perf: new URL(location.href).searchParams.get('perf') === '1',
    };
    if (!app) fetch('/health', {signal: AbortSignal.timeout(4000)})
        .then(response => response.ok ? response.json() : {})
        .then(info => {
            transport.entryUrl = info.entry_url ?? (info.setup_url || transport.entryUrl);
            transport.entryQr = info.entry_qr || '';
        })
        .catch(() => {});
    transport.openHomeLink = url => location.assign(url);
    transport.copyInvite = () => {
        const showLink = () => window.prompt('复制邀请链接', transport.invite);
        if (navigator.clipboard) {
            navigator.clipboard.writeText(transport.invite).then(() => {
                transport.error = '邀请链接已复制';
                setTimeout(() => {
                    if (transport.error === '邀请链接已复制') transport.error = '';
                }, 3000);
            }, showLink);
        } else showLink();
    };
    let endpoint, lastInvite = '', canRetryByCode = false;
    const bridge = new LLBridge({
        version: 2,
        extraModes: {run_gun_loadouts2: 1},
        WebSocket: app?.WebSocket,
        storage: app ? {
            getItem: key => sessionStorage.getItem(endpoint.origin + ':' + key),
            setItem: (key, value) => sessionStorage.setItem(endpoint.origin + ':' + key, value),
            removeItem: key => sessionStorage.removeItem(endpoint.origin + ':' + key),
        } : undefined,
        onStatus(kind, detail) {
            if (kind === 'stopped' && canRetryByCode && bridge.lastError === 'invalid_reconnect_token') {
                canRetryByCode = false;
                if (bridge.resetRejectedToken(bridge.code)) return;
            }
            if (kind === 'ended' || kind === 'stopped') {
                if (!app) {
                    try { sessionStorage.removeItem('ttgames-lan-active'); } catch (_) {}
                }
                if (kind === 'ended' || transport.slot) transport.ended = true;
            }
            if (kind === 'connected') {
                canRetryByCode = false;
                if (!app) {
                    try {
                        sessionStorage.setItem('ttgames-lan-active', bridge.code);
                        if (directInvite && params.has('room') && bridge.code === invite) {
                            params.delete('room');
                            params.delete('app_port');
                            history.replaceState(history.state, '', page.href);
                        }
                    } catch (_) {}
                }
            }
            transport.ready = kind === 'connected' || (kind === 'error' && bridge.welcomed);
            transport.error = app && kind === 'disconnected' && !transport.slot
                ? '无法连接房主，请检查 Wi-Fi、局域网权限和邀请链接'
                : ({connecting: '连接中…', disconnected: '连接中断，正在重连'})[kind] || detail || '';
        },
        onState() {
            const now = performance.now();
            if (transport.lastSnapshotAt !== null) {
                transport.maxSnapshotGap = Math.max(transport.maxSnapshotGap, now - transport.lastSnapshotAt);
            }
            transport.lastSnapshotAt = now;
            transport.slot = bridge.slot;
            const raw = bridge.takeState();
            if (raw !== transport.state) {
                transport.state = raw;
                transport.stateRevision++;
            }
        },
    });
    const requestId = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), n => n.toString(16).padStart(2, '0')).join('');
    async function request(path, body) {
        const response = await fetch(path, {
            method: 'POST', headers: {'Content-Type': 'application/json'},
            body: JSON.stringify(body), signal: AbortSignal.timeout(8000),
        });
        if (!response.ok) {
            if (response.status === 404) throw new Error('当前网页未连接联机宿主');
            throw new Error((await response.json()).error || '请求失败');
        }
        return response.json();
    }
    transport.begin = async (mode, value) => {
        transport.reset();
        transport.error = '连接中…';
        canRetryByCode = mode === 'join';
        try {
            if (app) {
                if (mode !== 'join') throw new Error('请在电脑端建房');
                const target = endpoint && /^[0-9]{4}$/.test(value) ? {endpoint, code: value} : app.parseInvite(value);
                endpoint = bridge.location = target.endpoint;
                lastInvite = value;
                transport.invite = target.code;
                bridge.connect(target.code);
            } else if (mode === 'create') {
                transport.createId ||= requestId();
                const result = await request('/rooms', {request_id: transport.createId});
                bridge.hostToken = result.host_token;
                transport.invite = result.invite_url;
                bridge.connect(result.code);
            } else {
                if (!/^[0-9]{4}$/.test(value)) {
                    const url = new URL(value);
                    if (!['http:', 'https:'].includes(url.protocol) || url.username || url.password || !/^[0-9]{4}$/.test(url.searchParams.get('room'))) {
                        throw new Error('请输入四位房间码或邀请链接');
                    }
                    if (url.origin !== location.origin) { location.assign(url.href); return; }
                    value = url.searchParams.get('room');
                }
                bridge.hostToken = null;
                bridge.connect(value);
            }
        } catch (error) {
            transport.error = error.message || '连接失败';
        }
    };
    transport.send = raw => {
        if (!bridge.welcomed) return;
        const message = JSON.parse(raw);
        if (message.type === 'mode_input' || message.type === 'mode_action') {
            return bridge.send({...message, seq: ++bridge.seq, match_id: bridge.match}) ? bridge.seq : null;
        }
        if (message.type === 'input') return bridge.input(message.dx, message.dy, message.shoot) ? bridge.seq : null;
        else if (message.type === 'action') bridge.action(message.action, message.key);
        else bridge.send(message);
    };
    transport.reset = () => {
        bridge.disconnect();
        bridge.hostToken = null;
        canRetryByCode = false;
        transport.ended = false;
        transport.slot = 0;
        transport.state = '';
        transport.lastSnapshotAt = null;
        transport.maxSnapshotGap = 0;
        transport.stateRevision++;
        transport.error = '';
        transport.ready = false;
        transport.leaveResult = false;
    };
    transport.leave = async () => {
        transport.leaveId ||= requestId();
        try {
            const body = {request_id: transport.leaveId, room_id: bridge.roomId, token: bridge.token};
            if (app) await app.leave(endpoint, body);
            else await request('/rooms/leave', body);
            try {
                bridge.storage.removeItem('llonline:' + bridge.code);
                if (!app) sessionStorage.removeItem('ttgames-lan-active');
            } catch (_) {}
            transport.createId = transport.leaveId = '';
            transport.reset();
            transport.leaveResult = true;
        } catch (error) {
            transport.error = error.message || '退出失败，请重试';
        }
    };
    transport.noticeSeen = key => {
        try { return sessionStorage.getItem(key) === '1'; } catch (_) { return false; }
    };
    transport.markNotice = key => {
        try { sessionStorage.setItem(key, '1'); } catch (_) {}
    };
    const join = document.createElement('dialog');
    join.id = 'ttgames-lan-join';
    join.setAttribute('aria-labelledby', 'ttgames-lan-join-title');
    join.innerHTML = '<form method="dialog"><h2 id="ttgames-lan-join-title">加入房间</h2>' +
        '<label for="ttgames-lan-address">房间码或邀请链接</label>' +
        '<input id="ttgames-lan-address" autocomplete="off" autocapitalize="off" spellcheck="false" ' +
        `placeholder="${app ? '首次加入请粘贴房主的完整链接' : '输入四位房间码'}" maxlength="300" required>` +
        '<div><button value="cancel" formnovalidate>取消</button><button value="join">加入房间</button></div></form>';
    document.body.append(join);
    const field = join.querySelector('input');
    for (const type of ['keydown', 'keypress', 'keyup']) join.addEventListener(type, event => event.stopPropagation());
    join.addEventListener('close', () => {
        transport.joinResult = join.returnValue === 'join' ? 'join' : 'cancel';
        if (transport.joinResult === 'join') transport.begin('join', field.value.trim());
    });
    transport.promptJoin = () => {
        join.returnValue = '';
        transport.joinResult = '';
        field.value = app ? lastInvite : invite;
        join.showModal();
        field.focus();
    };
})();
