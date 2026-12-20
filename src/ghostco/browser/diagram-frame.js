// Runs in an opaque-origin iframe. Only the fixed, bundled scripts may run.
(() => {
    "use strict";
    const send = (type, height = 0) => parent.postMessage({type, height}, "*");
    async function receive(event) {
        if (parent === window || event.source !== parent || event.origin !== new URL(location.href).origin ||
            typeof event.data !== "string") return;
        window.removeEventListener("message", receive);
        try {
            const input = event.data;
            if (!input || input.length > 8192) throw Error();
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
            picture.style.minWidth = Math.min(1300, picture.viewBox.baseVal.width) + "px";
            picture.style.width = "100%";
            picture.style.height = "auto";
            const size = () => {
                const h = picture.getBoundingClientRect().height;
                // A source toggle hides the frame. Keep its last valid size while hidden.
                if (h > 0) send("gc-drawn", Math.ceil(h) + 26);
            };
            new ResizeObserver(size).observe(picture);
            size();
        } catch {
            document.body.replaceChildren();
            send("gc-invalid");
        }
    }
    window.addEventListener("message", receive);
    send("gc-ready");
})();
