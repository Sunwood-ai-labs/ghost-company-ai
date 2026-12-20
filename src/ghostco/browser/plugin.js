// Web App only. No service credentials, message access or external resources.
(() => {
    "use strict";
    const pluginId = __GHOST_ID__;
    const wallpaper = __GHOST_CSS__;
    const sheet = __GHOST_MENU__;
    const project = "https://github.com/Sunwood-ai-labs/ghost-company-ai/";
    const guides = [
        ["依頼と担当", "blob/develop/docs/office.md"],
        ["DMでの承認", "blob/develop/README.md#本人の-dm-から動かす"],
        ["差分と検査結果", "blob/develop/docs/workflow.md"],
        ["資料の共有設定", "blob/develop/docs/browser.md"],
        ["開発予定", "blob/develop/docs/roadmap.md"],
        ["最新版を入手", "releases/latest"],
    ];

    function put(parent, tag, text, cls) {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        if (text) el.textContent = text;
        parent.append(el);
        return el;
    }

    window.registerPlugin(pluginId, {
        initialize(registry) {
            const background = put(document.head, "style", wallpaper);
            background.id = "ghostco-wallpaper";
            const css = put(document.head, "style", sheet);
            const dialog = put(document.body, "dialog");
            dialog.id = "ghostco-guide";
            dialog.lang = "ja";
            dialog.setAttribute("aria-labelledby", "ghostco-guide-title");
            const head = put(dialog, "div", "", "gc-head");
            put(head, "h2", "Ghost Company").id = "ghostco-guide-title";
            const close = put(head, "button", "閉じる");
            close.type = "button";
            close.addEventListener("click", () => dialog.close());
            const main = put(dialog, "div", "", "gc-main");
            put(main, "h3", "仕事を頼むには");
            put(main, "p", "登録した依頼主が「@all」と依頼を送ります。参加者は依頼の下の「返信」を開くと、進み具合を確認できます。");
            const roles = put(main, "ul");
            for (const name of ["リン　受付", "シオリ　調査", "タクミ　開発", "ミオ　検査（QA）"]) {
                put(roles, "li", name);
            }
            put(main, "p", "実行の承認と詳しい結果は、依頼主とリンのDMに届きます。呼び名を変更した部屋では、依頼主が !members で確認できます。");
            put(main, "h3", "使い方と設定");
            const links = put(main, "nav");
            links.setAttribute("aria-label", "GitHubの公開資料を別タブで開く");
            for (const [label, path] of guides) {
                const a = put(links, "a", label);
                a.href = project + path;
                a.rel = "noopener noreferrer";
                a.target = "_blank";
                const arrow = put(a, "span", "↗");
                arrow.setAttribute("aria-hidden", "true");
            }
            put(main, "p", "リンク先はGitHubです。資料の共有は、ブラウザ担当のPCで ghostco panel を起動し、そのPCで設定します。");
            const toggle = put(main, "label");
            const box = put(toggle, "input");
            box.type = "checkbox";
            box.checked = true;
            put(toggle, "span", "会話の背景にGhostを表示する");
            box.addEventListener("change", () => { background.disabled = !box.checked; });
            put(main, "small", "このタブを再読み込みすると初期設定に戻ります。強制色や高コントラストの環境では自動で無地になります。");
            const open = () => {
                if (dialog.isConnected && !dialog.open) {
                    dialog.showModal();
                    dialog.scrollTop = 0;
                    close.focus();
                }
            };
            const label = "Ghost Company の使い方";
            const icon = window.React ? window.React.createElement("span", {
                "aria-label": label, id: "ghostco-guide-icon", style: {fontSize: "19px"},
            }, "👻") : "👻";
            registry.registerChannelHeaderButtonAction(icon, open, label, label);
            registry.registerMainMenuAction(label, open, icon);
            this.cleanup = () => {
                if (dialog.open) dialog.close();
                for (const node of [dialog, css, background]) node.remove();
            };
        },
        uninitialize() {
            if (this.cleanup) this.cleanup();
        },
    });
})();
