// Only presentation preferences belong in browser storage. Messages and
// approval data stay in Mattermost and never pass through a translator.
const languageKey = pluginId + ".language.v1";
let activeLanguage = "ja";
function ghostLanguage() { return activeLanguage; }
function tr(ja, en) { return ghostLanguage() === "en" ? en : ja; }
function initializeLanguage(store) {
    const users = store.getState().entities.users;
    const locale = users.profiles[users.currentUserId]?.locale || navigator.language;
    activeLanguage = /^en(?:-|$)/i.test(locale) ? "en" : "ja";
    try {
        const language = window.localStorage.getItem(languageKey);
        if (language === "en" || language === "ja") activeLanguage = language;
    } catch { /* This tab can still switch languages. */ }
}
function changeLanguage(language) {
    if (language !== "en" && language !== "ja") return false;
    activeLanguage = language;
    let stored = false;
    try {
        window.localStorage.setItem(languageKey, language);
        stored = true;
    } catch { /* Report temporary storage to the person making the change. */ }
    window.dispatchEvent(new Event("ghostco-language"));
    return stored;
}
function displayName(value) {
    if (ghostLanguage() !== "en") return value;
    const names = {"みんな":"Everyone","リン":"Rin","シオリ":"Shiori","タクミ":"Takumi","ミオ":"Mio"};
    return Object.hasOwn(names, value) ? names[value] : value;
}
function requestPrefix(role, team) {
    // The non-localized role handles are accepted directly by Office.command.
    const roles = {all:"team",research:"research",dev:"dev",qa:"qa"};
    const names = {all:"みんな",research:team[1],dev:team[2],qa:team[3]};
    if (!Object.hasOwn(roles, role)) throw new Error("Unknown role");
    // An invalid directory label must never become a broadcast mention.
    const name = names[role];
    const safe = typeof name === "string" && /^[ぁ-ゖァ-ヶー\p{Script=Han}]{2,10}$/u.test(name);
    return "@" + tr(safe ? name : roles[role], roles[role]);
}

function useGhostLanguage() {
    const [lang, setLang] = window.React.useState(ghostLanguage);
    window.React.useEffect(() => {
        const refresh = () => setLang(ghostLanguage());
        window.addEventListener("ghostco-language", refresh);
        refresh();
        return () => window.removeEventListener("ghostco-language", refresh);
    }, []);
    return lang;
}
function GhostLabel({ja,en}) { return useGhostLanguage() === "en" ? en : ja; }
function localizedLabel(ja, en) {
    return window.React.createElement(GhostLabel, {ja, en});
}
