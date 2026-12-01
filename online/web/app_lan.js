/* Adapt the installed app's native connection to the shared room client. */
(() => {
    const capacitor = window.Capacitor;
    const socket = capacitor?.Plugins?.TTGamesLAN;
    const http = capacitor?.Plugins?.CapacitorHttp;
    if (!capacitor?.isNativePlatform?.() || !socket || !http) return;

    let active, subscription, nextId = 0;
    class NativeWebSocket {
        constructor(url) {
            this.id = String(++nextId);
            this.readyState = 0;
            active = this;
            subscription ??= Promise.resolve(socket.addListener('socket', event => {
                if (active?.id === event.id) active.dispatch(event);
            }));
            subscription.then(() => {
                if (active === this) return socket.connect({id: this.id, url});
            }).catch(error => this.failed(error));
        }

        dispatch(event) {
            if (event.kind === 'open') {
                this.readyState = 1;
                this.onopen?.();
            } else if (event.kind === 'message') {
                this.onmessage?.({data: event.data});
            } else if (event.kind === 'close') {
                this.readyState = 3;
                active = null;
                this.onclose?.(event);
            }
        }

        failed(error) {
            if (active !== this) return;
            this.close();
            this.onclose?.({code: 1006, reason: error.message});
        }

        send(data) {
            socket.send({id: this.id, data}).catch(error => this.failed(error));
        }

        close() {
            if (this.readyState === 3) return;
            this.readyState = 3;
            if (active === this) active = null;
            socket.close({id: this.id}).catch(() => {});
        }
    }

    function parseInvite(value) {
        let link;
        try { link = new URL(value); }
        catch (_) { throw new Error('请粘贴房主提供的完整邀请链接'); }
        const code = link.searchParams.get('room') || '';
        const port = link.searchParams.get('app_port') || '';
        const host = link.hostname;
        const local = /^\d+\.\d+\.\d+\.\d+$/.test(host)
            && (/^(10\.|192\.168\.)/.test(host) || /^172\.(1[6-9]|2\d|3[01])\./.test(host));
        if (!['http:', 'https:'].includes(link.protocol) || link.username || link.password
            || !local || !/^[0-9]{4}$/.test(code)) {
            throw new Error('请输入同一 Wi-Fi 下电脑房主的邀请链接');
        }
        if (!/^[0-9]{1,5}$/.test(port) || Number(port) < 1 || Number(port) > 65535) {
            throw new Error('此链接缺少 App 联机端口，请让房主更新游戏并重新建房');
        }
        return {code, endpoint: new URL(`http://${host}:${port}/`)};
    }

    window.ttgamesAppLAN = {
        WebSocket: NativeWebSocket,
        parseInvite,
        async leave(endpoint, body) {
            const result = await http.post({
                url: new URL('/rooms/leave', endpoint).href,
                headers: {'X-TTgames-App': '1', 'Content-Type': 'application/json'},
                data: body, connectTimeout: 5000, readTimeout: 5000, disableRedirects: true,
            });
            if (result.status !== 200) throw new Error(result.data?.error || '退出失败，请重试');
        },
    };
})();
