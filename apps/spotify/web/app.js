/* TV-first Spotify experience for MiddleTV.
 *
 * Python owns authentication, Web API requests and Spotify Connect commands.
 * This file only renders the real snapshot it receives and forwards user
 * intent through the narrow QWebChannel bridge. No music metadata is created
 * here, and no token is stored by the page.
 */
(function () {
    "use strict";

    const state = {
        bridge: null,
        snapshot: null,
        items: new Map(),
        heroItem: null,
        detailItem: null,
        currentView: "home",
        layer: null,
        keyboardVisible: false,
        webPlayer: null,
        webPlayerReady: false,
        webPlayerTarget: false,
        webPlayerDeviceId: "",
        webPlayerMessage: "",
        toastTimer: null,
        pollTimer: null,
        sdkLoading: false,
        firstSnapshot: true
    };

    const $ = (selector, root) => (root || document).querySelector(selector);
    const $$ = (selector, root) => Array.from((root || document).querySelectorAll(selector));

    const VIEWS = {
        home: "home-view",
        search: "search-view",
        library: "library-view",
        settings: "settings-view"
    };

    const LAYERS = {
        detail: "detail-view",
        now: "now-view"
    };

    const KEYBOARD_ROWS = [
        ["1", "2", "3", "4", "5", "6", "7", "8", "9", "0"],
        ["q", "w", "e", "r", "t", "y", "u", "i", "o", "p"],
        ["a", "s", "d", "f", "g", "h", "j", "k", "l"],
        ["z", "x", "c", "v", "b", "n", "m", "-", "'"]
    ];

    function parseJson(value, fallback) {
        if (value === null || value === undefined || value === "") {
            return fallback;
        }
        if (typeof value === "object") {
            return value;
        }
        try {
            const parsed = JSON.parse(String(value));
            return parsed === null || parsed === undefined ? fallback : parsed;
        } catch (error) {
            return fallback;
        }
    }

    function bridgeCall(name, args, callback) {
        const bridge = state.bridge;
        if (!bridge || typeof bridge[name] !== "function") {
            if (callback) {
                callback(null);
            }
            return;
        }
        const values = Array.isArray(args) ? args.slice() : [];
        if (callback) {
            values.push(callback);
        }
        try {
            bridge[name].apply(bridge, values);
        } catch (error) {
            if (callback) {
                callback(null);
            }
        }
    }

    function bridgeValue(name, args, callback) {
        if (typeof callback !== "function") {
            bridgeCall(name, args);
            return;
        }
        let delivered = false;
        const deliver = (value) => {
            if (delivered) {
                return;
            }
            delivered = true;
            callback(value);
        };
        const bridge = state.bridge;
        if (!bridge || typeof bridge[name] !== "function") {
            deliver(null);
            return;
        }
        try {
            const result = bridge[name].apply(bridge, (args || []).concat([deliver]));
            if (result !== undefined) {
                deliver(result);
            }
        } catch (error) {
            deliver(null);
        }
    }

    function initials(title) {
        const words = String(title || "")
            .split(/\s+/)
            .filter((word) => /^[a-z0-9]/i.test(word));
        const value = words.slice(0, 2).map((word) => word[0].toUpperCase()).join("");
        return value || "♪";
    }

    function renderArtwork(element, url, title) {
        if (!element) {
            return;
        }
        element.textContent = "";
        element.classList.add("artwork-fallback");
        if (!url) {
            element.textContent = initials(title);
            return;
        }
        const image = document.createElement("img");
        image.alt = "";
        image.decoding = "async";
        image.loading = "lazy";
        image.src = url;
        image.addEventListener("load", () => element.classList.remove("artwork-fallback"));
        image.addEventListener("error", () => {
            image.remove();
            element.classList.add("artwork-fallback");
            element.textContent = initials(title);
        });
        element.appendChild(image);
    }

    function setText(selector, value) {
        const element = $(selector);
        if (element) {
            element.textContent = value === null || value === undefined ? "" : String(value);
        }
    }

    function setDisabled(selector, disabled) {
        const element = $(selector);
        if (element) {
            element.disabled = Boolean(disabled);
        }
    }

    function toast(message) {
        const element = $("#toast");
        if (!element) {
            return;
        }
        element.textContent = String(message || "");
        element.hidden = false;
        window.clearTimeout(state.toastTimer);
        state.toastTimer = window.setTimeout(() => {
            element.hidden = true;
        }, 4600);
    }

    function formatTime(milliseconds) {
        const total = Math.max(0, Math.floor(Number(milliseconds || 0) / 1000));
        const minutes = Math.floor(total / 60);
        const seconds = total % 60;
        return `${minutes}:${String(seconds).padStart(2, "0")}`;
    }

    function itemKey(prefix, index) {
        return `${prefix}:${index}`;
    }

    function registerItem(key, item) {
        if (item && typeof item === "object") {
            state.items.set(key, item);
        }
        return key;
    }

    function createCard(item, key) {
        const card = document.createElement("button");
        card.type = "button";
        card.className = "media-card";
        card.dataset.focusable = "true";
        card.dataset.action = "open";
        card.dataset.itemKey = key;
        card.setAttribute("aria-label", `${item.title || "Unknown"} — open details`);

        const artwork = document.createElement("div");
        artwork.className = "media-art";
        renderArtwork(artwork, item.image_url, item.title);

        const badge = document.createElement("span");
        badge.className = "media-type";
        badge.textContent = item.type_label || item.type || "Item";
        artwork.appendChild(badge);

        const title = document.createElement("span");
        title.className = "media-title";
        title.textContent = item.title || "Unknown";

        const subtitle = document.createElement("span");
        subtitle.className = "media-subtitle";
        subtitle.textContent = item.subtitle || item.owner || item.type_label || "";

        card.append(artwork, title, subtitle);
        return card;
    }

    function emptyShelf(message) {
        const empty = document.createElement("div");
        empty.className = "shelf-empty";
        empty.textContent = message || "No real Spotify data was returned for this shelf.";
        return empty;
    }

    function buildShelf(shelf, prefix) {
        const section = document.createElement("section");
        section.className = "shelf";
        section.dataset.shelf = shelf.key || "";

        const heading = document.createElement("div");
        heading.className = "shelf-heading";
        const title = document.createElement("h2");
        title.className = "shelf-title";
        title.textContent = shelf.title || "Spotify";
        heading.appendChild(title);
        if (shelf.subtitle) {
            const subtitle = document.createElement("p");
            subtitle.className = "shelf-subtitle";
            subtitle.textContent = shelf.subtitle;
            heading.appendChild(subtitle);
        }
        section.appendChild(heading);

        if (!Array.isArray(shelf.items) || shelf.items.length === 0) {
            section.appendChild(emptyShelf(shelf.subtitle));
            return section;
        }

        const row = document.createElement("div");
        row.className = "shelf-row";
        shelf.items.forEach((item, index) => {
            if (!item || typeof item !== "object") {
                return;
            }
            const key = registerItem(itemKey(`${prefix}:${shelf.key || "shelf"}`, index), item);
            row.appendChild(createCard(item, key));
        });
        section.appendChild(row);
        return section;
    }

    function renderShelves(shelves, containerSelector, prefix) {
        const container = $(containerSelector);
        if (!container) {
            return;
        }
        container.textContent = "";
        if (!Array.isArray(shelves) || shelves.length === 0) {
            container.appendChild(emptyShelf("No Spotify shelves are available for this account yet."));
            return;
        }
        shelves.forEach((shelf) => {
            if (shelf && typeof shelf === "object") {
                container.appendChild(buildShelf(shelf, prefix));
            }
        });
    }

    function renderHero(hero) {
        state.heroItem = hero && hero.item ? hero.item : null;
        const item = state.heroItem;
        setText("#hero-kicker", hero && hero.kicker ? hero.kicker : "FEATURED PLAYLIST");
        setText("#hero-title", item && item.title ? item.title : "Sign in to load Spotify");
        setText(
            "#hero-description",
            hero && hero.description
                ? hero.description
                : "Real playlists and artwork appear here after Spotify responds."
        );
        renderArtwork($("#hero-art"), item ? item.image_url : "", item ? item.title : "");
        const playable = Boolean(item && hero && hero.playable);
        setDisabled("#hero-play", !playable);
        setDisabled("#hero-shuffle", !playable);
    }

    function renderNow(now) {
        now = now || {};
        setText("#now-title", now.title || "Nothing playing");
        setText("#now-subtitle", now.subtitle || "Choose something from your library");
        let deviceText = now.device_text || "";
        if (!deviceText) {
            deviceText = now.device ? `Playing on ${now.device}` : "No playback device selected";
        }
        setText("#now-device", deviceText);
        renderArtwork($("#now-art"), now.image_url, now.title || "Spotify");

        const duration = Math.max(0, Number(now.duration_ms || 0));
        const position = Math.max(0, Math.min(duration, Number(now.position_ms || 0)));
        const percent = duration ? (position / duration) * 100 : 0;
        const progress = $("#now-progress");
        if (progress) {
            progress.style.width = `${percent.toFixed(2)}%`;
        }
        setText("#now-elapsed", formatTime(position));
        setText("#now-duration", formatTime(duration));

        const play = $('.round-button.play[data-action="transport"]');
        if (play) {
            play.textContent = now.is_playing ? "❚❚ Pause" : "▶ Play";
            play.dataset.command = "toggle";
        }
    }

    function renderDevices(devices) {
        const container = $("#device-list");
        if (!container) {
            return;
        }
        container.textContent = "";
        if (!Array.isArray(devices) || devices.length === 0) {
            container.appendChild(
                emptyShelf(
                    "No Spotify Connect devices found. Open Spotify on a phone, speaker or desktop, then Refresh Devices."
                )
            );
            return;
        }
        devices.forEach((device) => {
            if (!device || typeof device !== "object") {
                return;
            }
            const row = document.createElement("button");
            row.type = "button";
            row.className = "device-row";
            row.dataset.focusable = "true";
            row.dataset.action = "device";
            row.dataset.deviceId = device.id || "";
            row.dataset.itemKey = `device:${device.id || device.name || "unknown"}`;
            if (device.is_active) {
                row.classList.add("is-current");
            }

            const copy = document.createElement("span");
            const name = document.createElement("span");
            name.className = "device-name";
            name.textContent = device.name || "Spotify device";
            const kind = document.createElement("span");
            kind.className = "device-kind";
            kind.textContent = `${device.type || "Device"} · ${device.is_active ? "Active" : "Available"}`;
            copy.append(name, document.createElement("br"), kind);

            const stateLabel = document.createElement("span");
            stateLabel.className = "device-kind";
            stateLabel.textContent = device.volume_percent === undefined ? "" : `${device.volume_percent}%`;
            row.append(copy, stateLabel);
            container.appendChild(row);
        });
    }

    function renderSettings(snapshot) {
        const settingsStatus = snapshot.settings_status || snapshot.status || "Checking Spotify connection…";
        setText("#settings-status", settingsStatus);
        setText(
            "#settings-detail",
            snapshot.connected
                ? "Real Spotify data is loaded from your account. Playback commands go to the selected Connect device."
                : "Sign in to load real Spotify data and control Spotify Connect."
        );
        const webStatus = state.webPlayerMessage || (
            state.webPlayerTarget
                ? "This TV is selected for playback."
                : "Spotify Connect is the primary playback path."
        );
        setText("#web-player-status", webStatus);
    }

    function applySnapshot(raw) {
        const snapshot = parseJson(raw, null);
        if (!snapshot) {
            return;
        }
        const previousKey = document.activeElement && document.activeElement.dataset
            ? document.activeElement.dataset.itemKey
            : "";
        state.snapshot = snapshot;
        state.items.clear();
        state.heroItem = snapshot.hero && snapshot.hero.item ? snapshot.hero.item : null;

        setText("#account-status", snapshot.status || "Spotify data unavailable");
        setText("#data-status", snapshot.data_status || "Waiting for Spotify data");
        setText("#library-status", snapshot.data_status || snapshot.status || "");
        renderHero(snapshot.hero);
        renderShelves(snapshot.shelves, "#home-shelves", "home");
        renderShelves(snapshot.library, "#library-shelves", "library");
        renderNow(snapshot.now);
        renderDevices(snapshot.devices);
        renderSettings(snapshot);

        if (previousKey) {
            const replacement = $$("[data-item-key]").find(
                (element) => element.dataset.itemKey === previousKey
            );
            if (replacement) {
                window.requestAnimationFrame(() => focusElement(replacement, false));
            }
        } else if (state.firstSnapshot) {
            state.firstSnapshot = false;
            window.requestAnimationFrame(() => focusFirst());
        }
    }

    function showView(name) {
        const target = VIEWS[name] ? name : "home";
        state.currentView = target;
        Object.entries(VIEWS).forEach(([key, id]) => {
            const view = $(`#${id}`);
            if (view) {
                view.hidden = key !== target;
            }
        });
        $$(".nav-item").forEach((button) => {
            button.classList.toggle("is-active", button.dataset.section === target);
        });
        const labels = {
            home: "Home",
            search: "Search",
            library: "Your Library",
            settings: "Settings"
        };
        setText("#breadcrumb", labels[target] || "Home");
        closeLayer(false);
        if (target === "search") {
            window.requestAnimationFrame(() => {
                const input = $("#search-input");
                if (input) {
                    focusElement(input, false);
                }
            });
        }
    }

    function showLayer(name) {
        const target = LAYERS[name] ? name : null;
        if (!target) {
            return;
        }
        const returnFocus = document.activeElement;
        state.layer = target;
        Object.entries(LAYERS).forEach(([key, id]) => {
            const layer = $(`#${id}`);
            if (layer) {
                layer.hidden = key !== target;
            }
        });
        state.layerReturnFocus = returnFocus;
        window.requestAnimationFrame(() => {
            const layer = $(`#${LAYERS[target]}`);
            const preferred = layer ? $("[data-layer-focus]", layer) : null;
            const fallback = layer ? firstFocusable(layer) : null;
            focusElement(isVisible(preferred) ? preferred : (fallback || $("#main")), false);
        });
    }

    function closeLayer(restoreFocus) {
        Object.values(LAYERS).forEach((id) => {
            const layer = $(`#${id}`);
            if (layer) {
                layer.hidden = true;
            }
        });
        state.layer = null;
        if (restoreFocus !== false && state.layerReturnFocus && document.contains(state.layerReturnFocus)) {
            focusElement(state.layerReturnFocus, false);
        }
        state.layerReturnFocus = null;
    }

    function openItem(item) {
        if (!item || !item.uri) {
            toast("Spotify did not provide a playable URI for this item.");
            return;
        }
        state.detailItem = item;
        renderDetail(item, [], "Loading the real Spotify track list…");
        showLayer("detail");
        bridgeCall("openDetail", [JSON.stringify(item)]);
    }

    function renderDetail(item, tracks, status) {
        const detail = item || state.detailItem || {};
        setText("#detail-kicker", dialogKicker(detail));
        setText("#detail-title", detail.title || "Unknown");
        const subtitleParts = [];
        if (detail.artist) {
            subtitleParts.push(detail.artist);
        }
        if (detail.owner) {
            subtitleParts.push(detail.owner);
        }
        if (detail.total_items) {
            subtitleParts.push(`${detail.total_items} ${detail.type === "album" ? "tracks" : "items"}`);
        }
        setText("#detail-subtitle", subtitleParts.join(" · ") || detail.subtitle || "");
        setText("#detail-description", detail.description || "");
        renderArtwork($("#detail-art"), detail.image_url, detail.title);
        setDisabled("#detail-play", !detail.uri);
        setDisabled("#detail-shuffle", !detail.uri);
        setText("#detail-status", status || "");

        const list = $("#detail-tracks");
        if (!list) {
            return;
        }
        list.textContent = "";
        if (!Array.isArray(tracks) || tracks.length === 0) {
            list.appendChild(emptyShelf(status || "Spotify returned no tracks for this item."));
            return;
        }
        tracks.forEach((track, index) => {
            if (!track || typeof track !== "object") {
                return;
            }
            const key = registerItem(`detail:track:${index}`, track);
            const row = document.createElement("button");
            row.type = "button";
            row.className = "track-row";
            row.dataset.focusable = "true";
            row.dataset.action = "play-track";
            row.dataset.itemKey = key;
            row.setAttribute("aria-label", `Play ${track.title || "Unknown"}`);

            const number = document.createElement("span");
            number.className = "track-number";
            number.textContent = track.track_number || index + 1;
            const name = document.createElement("span");
            name.className = "track-name";
            name.textContent = track.title || "Unknown";
            const album = document.createElement("span");
            album.className = "track-album";
            album.textContent = track.artist || track.album || "";
            const duration = document.createElement("span");
            duration.className = "track-duration";
            duration.textContent = track.duration || "";
            row.append(number, name, album, duration);
            list.appendChild(row);
        });
    }

    function dialogKicker(item) {
        if (!item || !item.type) {
            return "SPOTIFY";
        }
        return String(item.type).toUpperCase();
    }

    function runSearch() {
        const input = $("#search-input");
        if (!input) {
            return;
        }
        const query = input.value.trim();
        if (!query) {
            setText("#search-hint", "Type something to search real Spotify music.");
            toast("Type something to search real Spotify music.");
            return;
        }
        setText("#search-hint", "Searching Spotify…");
        const container = $("#search-results");
        if (container) {
            container.textContent = "";
        }
        bridgeCall("search", [query]);
    }

    function renderSearchResults(items) {
        renderShelves(
            [{
                key: "search",
                title: "Results",
                subtitle: Array.isArray(items) && items.length
                    ? `${items.length} real Spotify result(s)`
                    : "Spotify returned no results",
                items: Array.isArray(items) ? items : []
            }],
            "#search-results",
            "search"
        );
        if (!Array.isArray(items) || items.length === 0) {
            setText("#search-hint", "Spotify returned no results. Try a different search.");
            return;
        }
        setText("#search-hint", `${items.length} result(s). Use arrows to browse and Enter to open.`);
    }

    function playItem(item, shuffle) {
        if (!item || !item.uri) {
            toast("Spotify did not provide a playable URI for this item.");
            return;
        }
        const payload = Object.assign({}, item, { shuffle: Boolean(shuffle) });
        if (state.webPlayerReady && state.webPlayerTarget && state.webPlayerDeviceId) {
            bridgeCall("playOnWebPlayer", [state.webPlayerDeviceId, JSON.stringify(payload)]);
        } else {
            bridgeCall("playItem", [JSON.stringify(payload)]);
        }
        showLayer("now");
    }

    function setVolumeDelta(delta) {
        const now = state.snapshot && state.snapshot.now ? state.snapshot.now : {};
        const current = Number(now.volume === undefined ? 50 : now.volume);
        const next = Math.max(0, Math.min(100, current + Number(delta || 0)));
        bridgeCall("setVolume", [next]);
    }

    function appendKeyboardValue(value) {
        const input = $("#search-input");
        if (!input) {
            return;
        }
        input.value = `${input.value}${value}`;
    }

    function keyboardKey(key) {
        if (key === "__backspace") {
            const input = $("#search-input");
            if (input) {
                input.value = input.value.slice(0, -1);
            }
            return;
        }
        if (key === "__clear") {
            const input = $("#search-input");
            if (input) {
                input.value = "";
            }
            return;
        }
        if (key === "__search") {
            hideKeyboard();
            runSearch();
            return;
        }
        appendKeyboardValue(key === "__space" ? " " : key);
    }

    function buildKeyboard() {
        const container = $("#keyboard-rows");
        if (!container || container.dataset.ready === "true") {
            return;
        }
        container.dataset.ready = "true";
        const addRow = (keys) => {
            const row = document.createElement("div");
            row.className = "keyboard-row";
            keys.forEach((key) => {
                const button = document.createElement("button");
                button.type = "button";
                button.className = "key-button";
                button.dataset.focusable = "true";
                button.dataset.action = "key";
                button.dataset.key = key;
                button.textContent = key.length === 1 ? key.toUpperCase() : key;
                row.appendChild(button);
            });
            container.appendChild(row);
        };
        KEYBOARD_ROWS.forEach(addRow);
        const special = document.createElement("div");
        special.className = "keyboard-row";
        const addSpecial = (label, key, className) => {
            const button = document.createElement("button");
            button.type = "button";
            button.className = `key-button ${className || ""}`.trim();
            button.dataset.focusable = "true";
            button.dataset.action = "key";
            button.dataset.key = key;
            button.textContent = label;
            special.appendChild(button);
        };
        addSpecial("Space", "__space", "space");
        addSpecial("⌫ Delete", "__backspace", "wide");
        addSpecial("Clear", "__clear", "wide");
        addSpecial("Search", "__search", "wide");
        container.appendChild(special);
    }

    function showKeyboard() {
        buildKeyboard();
        const keyboard = $("#screen-keyboard");
        if (!keyboard) {
            return;
        }
        state.keyboardVisible = true;
        keyboard.hidden = false;
        window.requestAnimationFrame(() => {
            const first = firstFocusable(keyboard);
            if (first) {
                focusElement(first, false);
            }
        });
    }

    function hideKeyboard(restoreInput) {
        const keyboard = $("#screen-keyboard");
        state.keyboardVisible = false;
        if (keyboard) {
            keyboard.hidden = true;
        }
        if (restoreInput !== false) {
            const input = $("#search-input");
            if (input) {
                window.requestAnimationFrame(() => focusElement(input, false));
            }
        }
    }

    function startWebPlayer() {
        if (!state.bridge) {
            toast("Open this view inside MiddleTV to connect Spotify.");
            return;
        }
        if (state.webPlayerReady) {
            state.webPlayerMessage = "This TV's web player is ready. Choose Use This TV to transfer playback.";
            renderSettings(state.snapshot || {});
            return;
        }
        if (state.sdkLoading) {
            return;
        }
        if (window.Spotify && window.Spotify.Player) {
            createWebPlayer();
            return;
        }
        state.sdkLoading = true;
        state.webPlayerMessage = "Loading Spotify's Web Playback SDK…";
        renderSettings(state.snapshot || {});
        const script = document.createElement("script");
        script.src = "https://sdk.scdn.co/spotify-player.js";
        script.async = true;
        script.addEventListener("load", () => {
            state.sdkLoading = false;
            createWebPlayer();
        });
        script.addEventListener("error", () => {
            state.sdkLoading = false;
            failWebPlayer("The Web Playback SDK could not be loaded. Spotify Connect remains active.");
        });
        document.body.appendChild(script);
    }

    function createWebPlayer() {
        if (!window.Spotify || !window.Spotify.Player) {
            failWebPlayer("The Web Playback SDK is unavailable. Spotify Connect remains active.");
            return;
        }
        bridgeValue("accessToken", [], (token) => {
            if (!token) {
                failWebPlayer("Sign in to Spotify before enabling TV audio. Connect remains active.");
                return;
            }
            let player;
            try {
                player = new window.Spotify.Player({
                    name: "MiddleTV",
                    getOAuthToken: (callback) => {
                        bridgeValue("accessToken", [], (freshToken) => callback(freshToken || ""));
                    },
                    volume: 0.8
                });
            } catch (error) {
                failWebPlayer(`TV audio could not start: ${error.message || "unknown error"}. Connect remains active.`);
                return;
            }
            state.webPlayer = player;
            player.addListener("ready", ({ device_id: deviceId }) => {
                state.webPlayerReady = true;
                state.webPlayerDeviceId = deviceId || "";
                state.webPlayerMessage = "TV audio is ready. Choose Use This TV to transfer playback.";
                bridgeCall("reportWebPlayerStatus", [state.webPlayerMessage]);
                renderSettings(state.snapshot || {});
            });
            player.addListener("not_ready", () => {
                state.webPlayerReady = false;
                state.webPlayerDeviceId = "";
                state.webPlayerMessage = "TV audio is not ready. Spotify Connect remains active.";
                renderSettings(state.snapshot || {});
            });
            player.addListener("initialization_error", ({ message }) => {
                failWebPlayer(`TV audio is unavailable in this build: ${message || "initialization failed"}. Connect remains active.`);
            });
            player.addListener("authentication_error", ({ message }) => {
                failWebPlayer(`TV audio authentication failed: ${message || "unknown error"}. Connect remains active.`);
            });
            player.addListener("account_error", ({ message }) => {
                failWebPlayer(`TV audio needs Spotify Premium: ${message || "account error"}. Connect remains active.`);
            });
            player.addListener("playback_error", ({ message }) => {
                failWebPlayer(`TV audio playback failed: ${message || "unknown error"}. Connect remains active.`);
            });
            player.connect();
        });
    }

    function failWebPlayer(message) {
        state.webPlayerReady = false;
        state.webPlayerTarget = false;
        state.webPlayerMessage = message;
        bridgeCall("reportWebPlayerStatus", [message]);
        renderSettings(state.snapshot || {});
        toast(message);
    }

    function useThisTv() {
        if (!state.webPlayerReady || !state.webPlayerDeviceId) {
            toast("Enable TV Audio first. Spotify Connect remains the fallback.");
            return;
        }
        state.webPlayerTarget = true;
        state.webPlayerMessage = "Transferring playback to this TV…";
        bridgeCall("transferToWebPlayer", [state.webPlayerDeviceId]);
        renderSettings(state.snapshot || {});
    }

    function handleAction(action, element) {
        switch (action) {
        case "section":
            showView(element.dataset.section || "home");
            break;
        case "open":
            openItem(state.items.get(element.dataset.itemKey));
            break;
        case "hero-play":
            playItem(state.heroItem, false);
            break;
        case "hero-shuffle":
            playItem(state.heroItem, true);
            break;
        case "detail-play":
            playItem(state.detailItem, false);
            break;
        case "detail-shuffle":
            playItem(state.detailItem, true);
            break;
        case "play-track":
            playItem(state.items.get(element.dataset.itemKey), false);
            break;
        case "search":
            runSearch();
            break;
        case "show-keyboard":
            showKeyboard();
            break;
        case "hide-keyboard":
            hideKeyboard();
            break;
        case "key":
            keyboardKey(element.dataset.key || "");
            break;
        case "transport":
            bridgeCall("transport", [element.dataset.command || "toggle"]);
            if (element.dataset.command === "toggle") {
                window.setTimeout(() => bridgeCall("transport", ["refresh"]), 300);
            }
            break;
        case "volume":
            setVolumeDelta(Number(element.dataset.delta || 0));
            break;
        case "refresh":
            bridgeCall("refreshData", []);
            toast("Refreshing real Spotify data…");
            break;
        case "refresh-devices":
            bridgeCall("refreshDevices", []);
            toast("Refreshing Spotify Connect devices…");
            break;
        case "signin":
            bridgeCall("signIn", []);
            toast("Complete Spotify sign-in in the browser window.");
            break;
        case "device":
            if (element.dataset.deviceId) {
                bridgeCall("selectDevice", [element.dataset.deviceId]);
                toast("Switching the Spotify Connect device…");
            }
            break;
        case "now":
            showLayer("now");
            break;
        case "web-player":
            startWebPlayer();
            break;
        case "use-tv":
            useThisTv();
            break;
        case "back":
            closeLayer();
            break;
        case "native":
            bridgeCall("nativeView", []);
            break;
        default:
            break;
        }
    }

    function handleBack() {
        if (state.keyboardVisible) {
            hideKeyboard();
            return "handled";
        }
        if (state.layer) {
            closeLayer();
            return "handled";
        }
        if (state.currentView !== "home") {
            showView("home");
            return "handled";
        }
        bridgeCall("close", []);
        return "handled";
    }

    function navigationRoot() {
        if (state.keyboardVisible) {
            return $("#screen-keyboard");
        }
        if (state.layer) {
            return $(`#${LAYERS[state.layer]}`);
        }
        return $("#app");
    }

    function isVisible(element) {
        if (!element || element.disabled || element.hidden) {
            return false;
        }
        const style = window.getComputedStyle(element);
        if (style.display === "none" || style.visibility === "hidden") {
            return false;
        }
        const rect = element.getBoundingClientRect();
        return rect.width > 1 && rect.height > 1;
    }

    function focusableElements(root) {
        if (!root) {
            return [];
        }
        return $$("[data-focusable='true'], button, input", root).filter(isVisible);
    }

    function firstFocusable(root) {
        return focusableElements(root)[0] || null;
    }

    function focusFirst() {
        const root = navigationRoot();
        const target = firstFocusable(root);
        if (target) {
            focusElement(target, false);
        }
    }

    function focusElement(element, scroll) {
        if (!element) {
            return;
        }
        try {
            element.focus({ preventScroll: true });
        } catch (error) {
            element.focus();
        }
        if (scroll !== false) {
            try {
                element.scrollIntoView({ block: "nearest", inline: "center", behavior: "smooth" });
            } catch (error) {
                element.scrollIntoView();
            }
        }
    }

    function moveFocus(direction) {
        const root = navigationRoot();
        const elements = focusableElements(root);
        if (!elements.length) {
            return;
        }
        const current = document.activeElement;
        if (!current || !elements.includes(current)) {
            focusElement(elements[0]);
            return;
        }
        const currentRect = current.getBoundingClientRect();
        const currentX = currentRect.left + currentRect.width / 2;
        const currentY = currentRect.top + currentRect.height / 2;
        let best = null;
        let bestScore = Infinity;

        elements.forEach((candidate) => {
            if (candidate === current) {
                return;
            }
            const rect = candidate.getBoundingClientRect();
            const x = rect.left + rect.width / 2;
            const y = rect.top + rect.height / 2;
            const dx = x - currentX;
            const dy = y - currentY;
            let primary;
            let cross;
            if (direction === "left") {
                if (dx > -4) {
                    return;
                }
                primary = Math.abs(dx);
                cross = Math.abs(dy);
            } else if (direction === "right") {
                if (dx < 4) {
                    return;
                }
                primary = Math.abs(dx);
                cross = Math.abs(dy);
            } else if (direction === "up") {
                if (dy > -4) {
                    return;
                }
                primary = Math.abs(dy);
                cross = Math.abs(dx);
            } else {
                if (dy < 4) {
                    return;
                }
                primary = Math.abs(dy);
                cross = Math.abs(dx);
            }
            const score = primary + cross * 2.2;
            if (score < bestScore) {
                bestScore = score;
                best = candidate;
            }
        });

        if (best) {
            focusElement(best);
        }
    }

    function activateCurrent() {
        const element = document.activeElement;
        if (!element || element === document.body) {
            return;
        }
        if (element.dataset && element.dataset.action) {
            handleAction(element.dataset.action, element);
            return;
        }
        if (element.tagName === "INPUT") {
            if (element.id === "search-input") {
                runSearch();
            }
            return;
        }
        element.click();
    }

    function onKeyDown(event) {
        const target = event.target;
        const tag = target && target.tagName ? target.tagName.toLowerCase() : "";
        const typing = tag === "input" || tag === "textarea";
        const key = event.key;

        if (key === "Escape" || key === "BrowserBack") {
            event.preventDefault();
            handleBack();
            return;
        }

        if (key === "Backspace" && !typing) {
            event.preventDefault();
            handleBack();
            return;
        }

        if (typing) {
            if (key === "Enter") {
                event.preventDefault();
                runSearch();
                return;
            }
            if (key === "ArrowUp" || key === "ArrowDown") {
                event.preventDefault();
                moveFocus(key === "ArrowUp" ? "up" : "down");
            }
            return;
        }

        if (key === "Enter" || key === " ") {
            event.preventDefault();
            activateCurrent();
            return;
        }

        if (key === "ArrowLeft" || key === "ArrowRight" || key === "ArrowUp" || key === "ArrowDown") {
            event.preventDefault();
            moveFocus(key.replace("Arrow", "").toLowerCase());
            return;
        }

        if (key === "PageUp" || key === "PageDown") {
            const root = state.layer || state.keyboardVisible
                ? navigationRoot()
                : $("#main");
            if (root) {
                root.scrollBy({
                    top: key === "PageDown" ? 360 : -360,
                    behavior: "smooth"
                });
                event.preventDefault();
            }
        }
    }

    function onClick(event) {
        const element = event.target.closest("[data-action]");
        if (!element || element.disabled) {
            return;
        }
        if (element.matches("input")) {
            return;
        }
        event.preventDefault();
        handleAction(element.dataset.action, element);
    }

    function bindBridge() {
        const bridge = state.bridge;
        if (!bridge) {
            return;
        }
        bridge.dataChanged.connect((raw) => applySnapshot(raw));
        bridge.searchResults.connect((raw) => renderSearchResults(parseJson(raw, [])));
        bridge.searchFailed.connect((message) => {
            setText("#search-hint", message || "Spotify search failed; no substitute results are shown.");
            renderSearchResults([]);
            toast(message || "Spotify search failed.");
        });
        bridge.detailLoading.connect(() => setText("#detail-status", "Loading the real Spotify track list…"));
        bridge.detailReady.connect((raw) => {
            const payload = parseJson(raw, null);
            if (!payload) {
                setText("#detail-status", "Spotify returned no detail data.");
                return;
            }
            state.detailItem = payload.item || state.detailItem;
            renderDetail(state.detailItem, payload.tracks || [], payload.status || "");
        });
        bridge.detailFailed.connect((message) => {
            setText("#detail-status", message || "Spotify request failed; no substitute track list is shown.");
            toast(message || "Spotify detail request failed.");
        });
        bridge.playbackChanged.connect((raw) => {
            const now = parseJson(raw, null);
            if (now) {
                renderNow(now);
            }
        });
        bridge.playbackFailed.connect((message) => toast(message || "Playback command failed."));
        bridge.requestFailed.connect((message) => toast(message || "Spotify request failed; no substitute content is shown."));
        bridge.webPlayerStatus.connect((message) => {
            state.webPlayerMessage = message || state.webPlayerMessage;
            renderSettings(state.snapshot || {});
        });
    }

    function boot() {
        buildKeyboard();
        document.addEventListener("keydown", onKeyDown, true);
        document.addEventListener("click", onClick, true);
        window.middleSpotifyBack = handleBack;

        if (!window.qt || !window.qt.webChannelTransport || !window.QWebChannel) {
            setText("#account-status", "Open this view inside MiddleTV to connect Spotify.");
            setText("#data-status", "Spotify bridge unavailable in a standalone browser.");
            return;
        }

        new window.QWebChannel(window.qt.webChannelTransport, (channel) => {
            state.bridge = channel.objects.middleSpotify;
            bindBridge();
            bridgeValue("snapshot", [], (raw) => {
                if (raw) {
                    applySnapshot(raw);
                } else {
                    setText("#account-status", "Waiting for Spotify data from MiddleTV…");
                }
            });
            state.pollTimer = window.setInterval(() => {
                if (state.snapshot && state.snapshot.connected && !state.layer) {
                    bridgeCall("transport", ["refresh"]);
                }
            }, 30000);
        });
    }

    if (document.readyState === "loading") {
        document.addEventListener("DOMContentLoaded", boot);
    } else {
        boot();
    }
}());
