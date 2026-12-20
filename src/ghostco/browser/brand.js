// Web App identity only. Keep native navigation, team avatars and notification semantics.
function mountIdentity(store, logo, identity) {
    const doc = document;
    const root = doc.documentElement;
    const source = identity?.system || logo;
    const savedIcons = new Map();
    const icons = new Map();
    const picker = 'link[rel="icon"][sizes]';
    const image = new Image();
    let closed = false;
    function updateIcons() {
        if (closed || !icons.size) return;
        for (const node of doc.head.querySelectorAll(picker)) {
            const href = node.getAttribute("href");
            if (!href || [...icons.values()].includes(href)) continue;
            const type = /favicon[-_.](default|mentions|unread)\b/i.exec(href)?.[1]?.toLowerCase();
            if (!type) continue;
            savedIcons.set(node, href);
            node.setAttribute("href", icons.get(type));
            node.dataset.gcBadge = type;
        }
    }
    image.onload = () => {
        if (closed) return;
        const tile = doc.createElement("canvas");
        tile.width = tile.height = 128;
        const ctx = tile.getContext("2d");
        if (!ctx) return;
        const ratio = Math.min(128 / image.naturalWidth,128 / image.naturalHeight);
        const w = ratio * image.naturalWidth, h = ratio * image.naturalHeight;
        for (const [type, color] of [["default", ""], ["unread", "#65edbd"], ["mentions", "#ff6652"]]) {
            ctx.clearRect(0,0,128,128);
            ctx.drawImage(image,(128-w)/2,(128-h)/2,w,h);
            if (color) {
                ctx.beginPath();
                ctx.arc(102, 26, 22, 0, Math.PI*2);
                ctx.fillStyle = color;
                ctx.fill();
                ctx.lineWidth = 7;
                ctx.strokeStyle = "#22224c";
                ctx.stroke();
                if (type === "mentions") {
                    ctx.fillStyle = "#191936";
                    ctx.font = "bold 32px sans-serif";
                    ctx.fillText("!", 96, 37);
                }
            }
            icons.set(type, tile.toDataURL("image/png"));
        }
        updateIcons();
    };
    const observer = new MutationObserver(updateIcons);
    observer.observe(doc.head, {subtree:true,childList:true,attributes:true,attributeFilter:["href"]});
    image.src = source;
    root.style.setProperty("--gc-system", 'url("' + source + '")');
    root.style.setProperty("--gc-cover", 'url("' + (identity?.channel || logo) + '")');
    root.classList.toggle("gc-custom-art", Boolean(identity));
    function select() {
        const {channels} = store.getState().entities;
        const c = channels.channels[channels.currentChannelId];
        const allowed = Boolean(c && ["O","P","G"].includes(c.type) && !c.delete_at);
        root.classList.toggle("gc-channel-art", allowed);
    }
    select();
    const stop = store.subscribe(select);
    return () => {
        closed = true;
        image.onload = null;
        observer.disconnect();
        stop();
        for (const [node, original] of savedIcons) {
            if (icons.get(node.dataset.gcBadge) === node.getAttribute("href")) node.setAttribute("href",original);
            delete node.dataset.gcBadge;
        }
        root.style.removeProperty("--gc-system");
        root.style.removeProperty("--gc-cover");
        root.classList.remove("gc-custom-art","gc-channel-art");
    };
}
