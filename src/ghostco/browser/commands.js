function ghostCommand(text) {
    if (typeof text !== 'string' || /[\r\n\v\f\u0085\u2028\u2029]/.test(text)) return '';
    const token = /^![a-z]+(?=[ \t]|$)/.exec(text);
    if (!token) return '';
    const known = [
        '!approve', '!reject', '!review', '!adopt', '!decline', '!revise',
        '!profile', '!check', '!ask', '!consult',
        '!status', '!stop', '!pause', '!resume', '!members', '!help',
        '!team', '!dev', '!research', '!qa',
        '!models', '!desk', '!tools', '!identity', '!memory', '!rule', '!skill', '!usage',
    ];
    return known.includes(token[0]) ? token[0] : '';
}

// Format the view only. Mattermost retains the original text for editing,
// copying and the receiver. No part of a message becomes an action.
function postCommand(post) {
    if (!post || post.type || post.edit_at || post.delete_at ||
        post.props?.from_webhook || post.props?.ghostco_root) return "";
    return ghostCommand(post.message);
}

function formatGhostCommand(post,message) {
    const prefix=postCommand(post);
    if (!prefix || message !== post.message) return message;
    return "**"+prefix+"**"+message.slice(prefix.length);
}

// The host renders the strong element. Only mark it when the source post,
// its message container and the first visible word all agree.
function GhostCommandMarker({postId, token}) {
    const marker = window.React.useRef(null);
    window.React.useLayoutEffect(() => {
        const sibling = marker.current?.parentElement;
        if (!sibling) return;
        const body = sibling.querySelector(".post-message__text");
        if (!body || !["postMessageText_"+postId, "rhsPostMessageText_"+postId].includes(body.id)) return;
        let active;
        function sync() {
            const first = body.querySelector("strong");
            if (active && active!==first) active.classList.remove("gc-chat-command");
            active = first;
            if (first) first.classList.toggle("gc-chat-command",
                first.textContent===token && body.textContent.startsWith(token) &&
                !first.closest("a, button, pre, code, blockquote, [role=button], [role=link]"));
        }
        sync();
        const watch = new MutationObserver(sync);
        watch.observe(body, {childList:true, subtree:true, characterData:true});
        return () => {
            watch.disconnect();
            active?.classList.remove("gc-chat-command");
        };
    },[postId,token]);
    return window.React.createElement("span",{hidden:true,ref:marker});
}
