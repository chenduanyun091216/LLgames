(() => {
    const activeTouches = new Set();
    window.ttgamesTouchActive = id => activeTouches.has(id);
    const syncTouches = event => {
        activeTouches.clear();
        for (let i = 0; i < event.touches.length; i++) {
            activeTouches.add(event.touches[i].identifier);
        }
    };
    for (const type of ['touchstart', 'touchend', 'touchcancel']) {
        window.addEventListener(type, syncTouches, {capture: true, passive: true});
    }
    window.addEventListener('blur', () => activeTouches.clear());
    document.addEventListener('visibilitychange', () => {
        if (document.hidden) activeTouches.clear();
    });

    const box = document.getElementById('infobox');
    const loading = document.getElementById('ttgames-loading');
    const startupArt = document.getElementById('ttgames-startup-art');
    const visibleViewport = window.visualViewport;
    let updateGameSize;
    let redrawTextLayer;
    if (visibleViewport) {
        const positionViewport = () => {
            if (visibleViewport.width <= 0 || visibleViewport.height <= 0) return;
            const style = document.documentElement.style;
            style.setProperty('--game-viewport-left', `${visibleViewport.offsetLeft}px`);
            style.setProperty('--game-viewport-top', `${visibleViewport.offsetTop}px`);
            style.setProperty('--game-viewport-right', `${visibleViewport.offsetLeft + visibleViewport.width}px`);
            style.setProperty('--game-viewport-bottom', `${visibleViewport.offsetTop + visibleViewport.height}px`);
            updateGameSize?.();
            if (loading.hidden) return;
            style.setProperty('--loading-center-x', `${visibleViewport.offsetLeft + visibleViewport.width / 2}px`);
            style.setProperty('--loading-center-y', `${visibleViewport.offsetTop + visibleViewport.height / 2}px`);
            style.setProperty('--loading-visible-width', `${visibleViewport.width}px`);
        };
        visibleViewport.addEventListener('resize', positionViewport);
        visibleViewport.addEventListener('scroll', positionViewport);
        window.addEventListener('resize', positionViewport);
        positionViewport();
    }
    const gameCanvas = document.getElementById('canvas');
    const canvas = document.getElementById('ttgames-ui');
    const styleKey = 'ttgames-visual-style';
    window.ttgamesSetVisualStyle = style => {
        const value = (style === 'vivid' || style === 'fresh') ? style : 'default';
        if (gameCanvas) gameCanvas.dataset.visualStyle = value;
        try {
            window.localStorage.setItem(styleKey, value);
        } catch {
            // Keep session visual style when storage is blocked.
        }
    };
    try {
        const savedStyle = window.localStorage.getItem(styleKey);
        if (savedStyle === 'vivid' || savedStyle === 'fresh') {
            window.ttgamesSetVisualStyle(savedStyle);
        }
    } catch {
        // Default style when storage is blocked.
    }
    // iPadOS can request desktop sites and identify itself as a Mac.
    window.ttgamesIPad = /iPad/.test(navigator.userAgent) ||
        (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);
    if (window.ttgamesIPad) {
        window.ttgamesSetSceneSize = (width, height, outputWidth, outputHeight) => {
            // Show the scene crop directly at viewport size, with a single browser resampling pass.
            gameCanvas.style.setProperty('--scene-scale-x', outputWidth / width);
            gameCanvas.style.setProperty('--scene-scale-y', outputHeight / height);
            gameCanvas.toggleAttribute('data-scene-crop', width !== outputWidth || height !== outputHeight);
        };
    }
    const query = window.location?.search || '';
    const showPerformance = /(?:\?|&)perf=1(?:&|$)/.test(query);
    const directPlay = /(?:\?|&)direct=1(?:&|$)/.test(query);
    if (showPerformance) {
        const stats = document.createElement('output');
        stats.id = 'ttgames-frame-stats';
        stats.style.cssText = 'position:fixed;top:calc(var(--game-top, 0px) + 2px);left:4px;z-index:30;pointer-events:none;max-width:calc(100vw - 20px);' +
            'font:12px monospace;color:white;background:#071b2bdd;padding:3px 6px';
        document.body.append(stats);
        let last = null, started = null, mode = '', intervals = [], refreshes = 0;
        const countRefresh = () => {
            refreshes++;
            requestAnimationFrame(countRefresh);
        };
        requestAnimationFrame(countRefresh);
        const resetSample = () => {
            last = started = null;
            intervals = [];
            stats.textContent = '';
        };
        document.addEventListener('visibilitychange', resetSample);
        window.ttgamesRecordFrame = (currentMode, resized = false) => {
            const now = performance.now();
            if (resized || document.hidden || currentMode !== mode) {
                mode = currentMode;
                resetSample();
            }
            if (document.hidden) return;
            if (last !== null) intervals.push(now - last);
            last = now;
            if (started === null) {
                started = now;
                refreshes = 0;
            }
            if (now - started < 1000 || !intervals.length) return;
            const sorted = [...intervals].sort((a, b) => a - b);
            const p95 = sorted[Math.ceil(sorted.length * .95) - 1];
            const label = {single: '单人', lan: '联机', idle: '菜单/暂停'}[mode] || mode;
            stats.textContent = `${label} · ${Math.round(intervals.length * 1000 / (now - started))} FPS` +
                ` · 浏览器 rAF ${Math.round(refreshes * 1000 / (now - started))} Hz` +
                ` · 帧间隔 P95 ${p95.toFixed(1)} / 最大 ${sorted.at(-1).toFixed(1)} ms` +
                ` · >50ms ${intervals.filter(value => value > 50).length}`;
            const build = document.getElementById('ttgames-version')?.textContent;
            if (build) stats.textContent += ' · ' + build;
            const network = window.ttgamesLAN;
            if (mode === 'lan' && network?.lastSnapshotAt != null) {
                stats.textContent += ' · 网络最大间隔 ' + Math.round(network.maxSnapshotGap) +
                    ' / 当前等待 ' + Math.round(now - network.lastSnapshotAt) + ' ms';
                network.maxSnapshotGap = 0;
            }
            started = now;
            intervals = [];
            refreshes = 0;
        };
    }
    const safeArea = document.getElementById('ttgames-safe-area');
    let cachedCanvasWidth = 0;
    let cachedCanvasHeight = 0;
    if (gameCanvas && typeof ResizeObserver !== 'undefined') {
        updateGameSize = () => {
            cachedCanvasWidth = canvas.clientWidth;
            cachedCanvasHeight = canvas.clientHeight;
            window.ttgamesViewportWidth = cachedCanvasWidth;
            window.ttgamesViewportHeight = cachedCanvasHeight;
            if (safeArea) {
                const game = canvas.getBoundingClientRect();
                const safe = safeArea.getBoundingClientRect();
                window.ttgamesSafeArea = [safe.left - game.left, safe.top - game.top,
                    game.right - safe.right, game.bottom - safe.bottom]
                    .map(inset => Math.max(0, Math.ceil(inset))).join(',');
            }
            redrawTextLayer?.();
        };
        const layoutObserver = new ResizeObserver(updateGameSize);
        layoutObserver.observe(canvas);
        if (safeArea) layoutObserver.observe(safeArea);
        updateGameSize();
    }
    const progress = loading.querySelector('progress');
    const loadingStatus = loading.querySelector('.loading-status');
    const loadingPercent = loading.querySelector('.loading-percent');
    const stages = ['正在加载浏览器运行环境', '正在下载游戏素材', '正在初始化游戏', '点击屏幕开始游戏'];
    const stageTargets = [0, 35, 80, 96];
    const stageLimits = [30, 75, 94, 98];
    let stage = 0;
    let target = 0;
    let displayed = 0;
    let previousTime = null;
    let finished = false;
    const drawProgress = () => {
        progress.value = displayed;
        loadingPercent.textContent = `${finished ? '' : '约 '}${Math.floor(displayed)}%`;
    };
    const finishProgress = () => {
        finished = true;
        displayed = 100;
        drawProgress();
    };
    const animateProgress = time => {
        if (finished) return;
        const elapsed = previousTime === null ? 0 : Math.min((time - previousTime) / 1000, 0.1);
        previousTime = time;
        target = Math.max(target, Math.min(stageLimits[stage], target + elapsed * 0.5));
        displayed += Math.min(target - displayed, elapsed * Math.max(1, (target - displayed) * 2));
        drawProgress();
        requestAnimationFrame(animateProgress);
    };
    drawProgress();
    requestAnimationFrame(animateProgress);
    const runtimeProgress = document.getElementById('progress');
    new MutationObserver(() => {
        if (stage === 0 && runtimeProgress.hasAttribute('value') && runtimeProgress.max > 0) {
            target = Math.max(target, Math.min(30, 30 * runtimeProgress.value / runtimeProgress.max));
        }
    }).observe(runtimeProgress, {attributes: true, attributeFilter: ['value', 'max']});
    window.ttgamesLoadStage = nextStage => {
        stage = Math.max(stage, Math.min(3, nextStage));
        target = Math.max(target, stageTargets[stage]);
        loadingStatus.textContent = stages[stage];
    };
    const button = document.getElementById('ttgames-fullscreen');
    const root = document.documentElement;
    const active = () => Boolean(document.fullscreenElement || document.webkitFullscreenElement);
    const request = root.requestFullscreen || root.webkitRequestFullscreen;
    const exit = document.exitFullscreen || document.webkitExitFullscreen;
    const update = () => {
        button.textContent = active() ? '×' : '⛶';
        button.title = active() ? '退出全屏' : '进入全屏';
        button.setAttribute('aria-label', button.title);
    };
    button.hidden = !request;
    button.addEventListener('click', async event => {
        event.stopPropagation();
        try {
            if (active()) await exit.call(document);
            else await request.call(root);
        } catch {
            button.title = '当前浏览器未允许全屏';
            button.setAttribute('aria-label', button.title);
        }
    });
    document.addEventListener('fullscreenchange', update);
    document.addEventListener('webkitfullscreenchange', update);

    window.ttgamesShowExited = () => {
        const dialog = document.createElement('dialog');
        dialog.id = 'ttgames-exited';
        dialog.setAttribute('aria-label', '游戏已退出');
        const status = document.createElement('p');
        status.textContent = '游戏已退出';
        const restart = document.createElement('button');
        restart.type = 'button';
        restart.textContent = '重新打开';
        restart.addEventListener('click', () => window.location.reload());
        dialog.addEventListener('cancel', event => event.preventDefault());
        dialog.append(status, restart);
        document.body.append(dialog);
        dialog.showModal();
    };

    const quality = document.getElementById('ttgames-quality');
    const qualityChoices = [...quality.querySelectorAll('input')];
    const resolutions = quality.querySelectorAll('label span');
    window.ttgamesShowResolutions = (...sizes) => {
        resolutions.forEach((label, i) => {
            label.textContent = `${sizes[2 * i]} × ${sizes[2 * i + 1]}`;
        });
    };
    const qualityKey = 'ttgames-render-density';
    let savedQuality;
    try {
        savedQuality = window.localStorage.getItem(qualityKey);
    } catch {
        // Settings remain usable when the browser blocks storage.
    }
    const initialQuality = qualityChoices.find(choice => choice.value === savedQuality)
        || qualityChoices.find(choice => choice.checked);
    initialQuality.checked = true;
    window.ttgamesRenderDensity = Number(initialQuality.value);
    quality.addEventListener('change', event => {
        if (!qualityChoices.includes(event.target)) return;
        window.ttgamesRenderDensity = Number(event.target.value);
        try {
            window.localStorage.setItem(qualityKey, event.target.value);
        } catch {
            // Keep the current session's selection.
        }
    });
    for (const event of ['pointerdown', 'pointerup', 'click', 'keydown', 'keyup']) {
        quality.addEventListener(event, input => input.stopPropagation());
    }

    let caching = false;
    const prepareCache = async () => {
        // The installed app ships these files, and performance samples skip the download.
        if (caching || directPlay || showPerformance || window.Capacitor?.isNativePlatform?.()) return;
        caching = true;
        const status = document.getElementById('ttgames-offline');
        const serviceWorker = navigator.serviceWorker;
        if (!window.isSecureContext || !serviceWorker) {
            status.textContent = '离线保存需要支持此功能的浏览器和可信 HTTPS';
            return;
        }
        const failed = () => { status.textContent = '离线资源保存失败，请联网刷新重试'; };
        status.textContent = '正在自动保存离线资源，请保持页面开启…';
        try {
            const registration = await serviceWorker.register('./sw.js');
            const worker = registration.active || registration.waiting || registration.installing;
            if (!worker) {
                failed();
                return;
            }
            const update = () => {
                if (worker.state === 'activated') {
                    status.textContent = '离线资源已保存，下次可以断网打开';
                    setTimeout(() => { status.textContent = ''; }, 6000);
                } else if (worker.state === 'redundant') {
                    failed();
                }
            };
            worker.addEventListener('statechange', update);
            update();
        } catch (error) {
            failed();
            console.warn('TTgames offline cache:', error);
        }
    };
    const ready = () => {
        if (box.textContent === 'Ready to start ! Please click/touch page') {
            box.textContent = '点击或触摸屏幕开始游戏';
            box.dataset.ready = '';
            box.setAttribute('role', 'button');
            box.tabIndex = 0;
            finishProgress();
            prepareCache();
        }
    };
    new MutationObserver(ready).observe(box, {childList: true, characterData: true, subtree: true});
    ready();
    box.addEventListener('click', () => {
        if (box.hasAttribute('data-ready') && window.MM) window.MM.UME = true;
    });
    box.addEventListener('keydown', event => {
        if (event.key === 'Enter' || event.key === ' ') {
            event.preventDefault();
            box.click();
        }
    });

    const ctx = canvas.getContext('2d');
    const buildVersion = document.getElementById('ttgames-version');
    const offlineStatus = document.getElementById('ttgames-offline');
    const fonts = {
        regular: [400, 'TTgames UI'],
        medium: [500, 'TTgames UI'],
        bold: [700, 'TTgames UI'],
        title: [900, 'TTgames Title'],
        number: [600, 'TTgames Numbers'],
    };
    let previous = '';
    let previousLayout = '';
    let previousLabels = [];
    let previousLabelKeys = [];
    let previousFullscreenSlot = '';
    let previousChromeState = '';
    let previousQualityBox = '';
    let lastTextFrame;
    const labelMetrics = new Map();
    redrawTextLayer = () => {
        if (lastTextFrame) drawLabels(...lastTextFrame);
    };
    window.addEventListener('resize', () => {
        cachedCanvasWidth = canvas.clientWidth;
        cachedCanvasHeight = canvas.clientHeight;
        redrawTextLayer();
    });
    // The scene keeps its logical resolution; this separate layer draws glyphs at device resolution.
    window.ttgamesDrawUI = (frame, width, height, inBattle, paused, cutscene = '', home = false,
                            qualityX = 0, qualityY = 0, qualityWidth = 0, qualityHeight = 0,
                            fullscreenX = 0, fullscreenY = 0, fullscreenSize = 0, evacuation = false) => {
        if (!finished) finishProgress();
        if (!loading.hidden) {
            gameCanvas.setAttribute('data-game-ready', '');
            loading.hidden = true;
            if (startupArt) startupArt.hidden = true;
        }
        const chromeKey = `${Boolean(home)}:${Boolean(paused)}:${Boolean(inBattle)}:${cutscene}:${Boolean(evacuation || fullscreenSize)}`;
        if (chromeKey !== previousChromeState) {
            previousChromeState = chromeKey;
            if (buildVersion) buildVersion.hidden = !home;
            if (offlineStatus) offlineStatus.hidden = !home || paused;
            button.hidden = Boolean(cutscene) || !request;
            button.toggleAttribute('data-menu', !inBattle);
            document.documentElement.toggleAttribute('data-evacuation-ui', Boolean(evacuation || fullscreenSize));
            canvas.style.transition = cutscene === 'ending' ? 'opacity 460ms ease-out' : '';
            canvas.style.opacity = cutscene ? '0' : '1';
        }
        const slot = fullscreenSize && inBattle ? [fullscreenX / width, fullscreenY / height, fullscreenSize / width] : [];
        const slotKey = slot.join(',');
        if (slotKey !== previousFullscreenSlot) {
            previousFullscreenSlot = slotKey;
            button.toggleAttribute('data-evacuation', Boolean(slot.length));
            if (slot.length) {
                button.style.setProperty('--evacuation-x', slot[0]);
                button.style.setProperty('--evacuation-y', slot[1]);
                button.style.setProperty('--evacuation-size', slot[2]);
            }
        }
        const hideQuality = !paused || !qualityWidth;
        if (quality.hidden !== hideQuality) quality.hidden = hideQuality;
        if (!hideQuality) {
            const cw = cachedCanvasWidth || canvas.clientWidth;
            const ch = cachedCanvasHeight || canvas.clientHeight;
            const qKey = `${cw}:${ch}:${width}:${height}:${qualityX}:${qualityY}:${qualityWidth}:${qualityHeight}`;
            if (qKey !== previousQualityBox) {
                previousQualityBox = qKey;
                const scaleX = cw / width;
                const scaleY = ch / height;
                quality.style.setProperty('--quality-left', `${qualityX * scaleX}px`);
                quality.style.setProperty('--quality-top', `${qualityY * scaleY}px`);
                quality.style.setProperty('--quality-width', `${qualityWidth * scaleX}px`);
                quality.style.setProperty('--quality-height', `${qualityHeight * scaleY}px`);
            }
        }
        if (cutscene) {
            lastTextFrame = undefined;
            return;
        }
        if (!ctx) return;
        prepareCache();
        lastTextFrame = [frame, width, height];
        drawLabels(frame, width, height);
    };

    function paintLabel(entry, scaleX, scaleY) {
        const [label, size, face, color, x, y, rw, rh, align] = entry;
        ctx.textAlign = align;
        const {font, rise} = fitLabel(label, size, face, rw, rh);
        ctx.font = font;
        const tx = Math.round((x + (align === 'center' ? rw / 2 : align === 'right' ? rw : 0)) * scaleX) / scaleX;
        const ty = Math.round((y + rh / 2 + rise) * scaleY) / scaleY;
        ctx.fillStyle = 'rgba(1, 9, 18, .85)';
        ctx.fillText(label, tx + 1 / scaleX, ty + 1 / scaleY);
        ctx.fillStyle = `rgb(${color.join(',')})`;
        ctx.fillText(label, tx, ty);
    }

    function rectsOverlap(a, b) {
        return a[4] - 5 < b[4] + b[6] + 5 && a[4] + a[6] + 5 > b[4] - 5 &&
               a[5] - 5 < b[5] + b[7] + 5 && a[5] + a[7] + 5 > b[5] - 5;
    }

    function drawLabels(frame, width, height) {
        const dpr = Math.min(3, window.devicePixelRatio || 1);
        const cw = cachedCanvasWidth || canvas.clientWidth;
        const ch = cachedCanvasHeight || canvas.clientHeight;
        const w = Math.max(1, Math.round(cw * dpr));
        const h = Math.max(1, Math.round(ch * dpr));
        const layout = `${w}:${h}:${width}:${height}`;
        const key = `${layout}:${frame}`;
        if (key === previous) return;
        previous = key;
        if (canvas.width !== w) canvas.width = w;
        if (canvas.height !== h) canvas.height = h;
        const scaleX = w / width;
        const scaleY = h / height;
        ctx.setTransform(scaleX, 0, 0, scaleY, 0, 0);
        const nextLabels = JSON.parse(frame);
        const nextKeys = nextLabels.map(e => `${e[0]}\0${e[1]}\0${e[2]}\0${e[3]}\0${e[4]}\0${e[5]}\0${e[6]}\0${e[7]}\0${e[8]}`);
        ctx.textBaseline = 'alphabetic';
        if (layout !== previousLayout) {
            ctx.clearRect(0, 0, width, height);
            for (const entry of nextLabels) paintLabel(entry, scaleX, scaleY);
        } else {
            const nextKeySet = new Set(nextKeys);
            const prevKeySet = new Set(previousLabelKeys);
            const dirtyBoxes = [];
            for (let i = 0; i < previousLabels.length; i++) {
                if (!nextKeySet.has(previousLabelKeys[i])) {
                    const entry = previousLabels[i];
                    ctx.clearRect(entry[4] - 4, entry[5] - 4, entry[6] + 8, entry[7] + 8);
                    dirtyBoxes.push(entry);
                }
            }
            const toPaint = new Set();
            for (let i = 0; i < nextLabels.length; i++) {
                const entry = nextLabels[i];
                if (!prevKeySet.has(nextKeys[i])) {
                    ctx.clearRect(entry[4] - 4, entry[5] - 4, entry[6] + 8, entry[7] + 8);
                    dirtyBoxes.push(entry);
                    toPaint.add(i);
                }
            }
            if (dirtyBoxes.length) {
                for (let i = 0; i < nextLabels.length; i++) {
                    if (toPaint.has(i)) continue;
                    const entry = nextLabels[i];
                    for (let j = 0; j < dirtyBoxes.length; j++) {
                        if (rectsOverlap(entry, dirtyBoxes[j])) {
                            toPaint.add(i);
                            break;
                        }
                    }
                }
                for (let i = 0; i < nextLabels.length; i++) {
                    if (toPaint.has(i)) paintLabel(nextLabels[i], scaleX, scaleY);
                }
            }
        }
        previousLayout = layout;
        previousLabels = nextLabels;
        previousLabelKeys = nextKeys;
    }

    function fitLabel(label, size, face, width, height) {
        const key = `${size}:${face}:${width}:${height}:${label}`;
        let fitted = labelMetrics.get(key);
        if (fitted) return fitted;
        const [weight, family] = fonts[face] ?? fonts.regular;
        let fontSize = size;
        for (;;) {
            ctx.font = `${weight} ${fontSize}px "${family}", "TTgames UI", system-ui, sans-serif`;
            const {width: advance, actualBoundingBoxAscent: ascent, actualBoundingBoxDescent: descent} = ctx.measureText(label);
            const fit = Math.min(1, width / Math.max(1, advance), height / Math.max(1, ascent + descent));
            if (fit >= 1 || fontSize <= 1) {
                fitted = {font: ctx.font, rise: (ascent - descent) / 2};
                break;
            }
            fontSize = Math.max(1, Math.min(fontSize - .1, Math.floor(fontSize * fit * 10) / 10));
        }
        if (labelMetrics.size >= 1024) labelMetrics.delete(labelMetrics.keys().next().value);
        labelMetrics.set(key, fitted);
        return fitted;
    }

    if (document.fonts) {
        const loadingFonts = Object.values(fonts).map(([weight, family]) => document.fonts.load(`${weight} 16px "${family}"`));
        // A static menu may have painted once before the faces finished loading.
        Promise.allSettled(loadingFonts).then(() => {
            previous = '';
            labelMetrics.clear();
            redrawTextLayer();
        });
    }
})();
