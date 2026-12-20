// Runs in an opaque-origin iframe. Only the fixed, bundled scripts may run.
(() => {
    "use strict";
    const send = (type, height = 0) => parent.postMessage({type, height}, "*");
    async function receive(event) {
        if (parent === window || event.source !== parent || event.origin !== new URL(location.href).origin) return;
        // Older callers send only the diagram source.
        const {input, lang} = typeof event.data === "string" ? {input:event.data, lang:"ja"} : event.data || {};
        if (typeof input !== "string" || (lang !== "ja" && lang !== "en")) return;
        window.removeEventListener("message", receive);
        try {
            if (!input || input.length > 8192) throw Error();
            document.documentElement.lang = lang;
            mermaid.initialize({
                startOnLoad: false, securityLevel: "strict", htmlLabels: false,
                flowchart: {htmlLabels: false, useMaxWidth: true, curve: "basis", nodeSpacing: 24},
                maxTextSize: 8192, maxEdges: 160, suppressErrorRendering: true, theme: "base",
                themeVariables: {
                    fontFamily: "system-ui, sans-serif", fontSize: "16px",
                    primaryColor: "#eeedff", primaryTextColor: "#252657", primaryBorderColor: "#6557c8",
                    lineColor: "#51488e", secondaryColor: "#c5f4e4", tertiaryColor: "#ffebd6",
                    background: "#ffffff", mainBkg: "#eeedff", clusterBkg: "#f7f7ff",
                    taskBkgColor: "#a4efdd", edgeLabelBackground: "#ffffff"
                }
            });
            const result = await mermaid.render("ghostFigure", input);
            const parsed = new DOMParser().parseFromString(result.svg, "image/svg+xml");
            const svg = parsed.documentElement;
            if (svg.localName !== "svg" || svg.querySelector("script,foreignObject,image,a,iframe,object,embed,animate,set")) throw Error();
            for (const el of [svg, ...svg.querySelectorAll("*")]) {
                for (const attr of el.attributes) {
                    if (/^on/i.test(attr.name) || attr.localName === "href" && !attr.value.startsWith("#")) throw Error();
                }
            }
            document.body.replaceChildren(document.importNode(svg, true));
            const picture = document.querySelector("svg");
            if (!picture.viewBox.baseVal.width || !picture.querySelector("path,rect,circle")) throw Error();
            const nativeWidth = Math.ceil(picture.viewBox.baseVal.width);
            picture.style.display = "block";
            picture.style.margin = "0 auto";
            picture.style.maxWidth = nativeWidth + "px";
            picture.style.width = "100%";
            picture.style.minWidth = "0";
            picture.style.height = "auto";
            const zoom = document.createElement("button");
            zoom.type = "button";
            const zoomIn = lang === "en" ? "Zoom in" : "拡大";
            const fit = lang === "en" ? "Fit to width" : "全体表示";
            zoom.textContent = zoomIn;
            zoom.setAttribute("aria-pressed", "false");
            zoom.style.cssText = "position:sticky;left:4px;top:0;z-index:1;min-height:44px;padding:5px 18px;margin:0 auto 4px;background:#eeedff;color:#383876;border:1px solid #aaa6d4;border-radius:10px;font:bold 14px system-ui;cursor:pointer";
            picture.before(zoom);
            let expanded = false;
            zoom.addEventListener("click", () => {
                expanded = !expanded;
                picture.style.width = expanded ? nativeWidth + "px" : "100%";
                zoom.textContent = expanded ? fit : zoomIn;
                zoom.setAttribute("aria-pressed", String(expanded));
                if (!expanded) window.scrollTo(0,0);
                size();
            });
            const size = () => {
                const h = picture.getBoundingClientRect().height;
                // A source toggle hides the frame. Keep its last valid size while hidden.
                zoom.hidden = !expanded && nativeWidth <= document.documentElement.clientWidth - 8;
                if (h > 0) send("gc-drawn", Math.ceil(h) + (zoom.hidden ? 12 : 66));
            };
            new ResizeObserver(size).observe(picture);
            window.addEventListener('resize',size);
            size();
        } catch {
            document.body.replaceChildren();
            send("gc-invalid");
        }
    }
    window.addEventListener("message", receive);
    send("gc-ready");
})();
