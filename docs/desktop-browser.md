# Ask an employee to read a page on this PC

[日本語](browser.md) · [Resident office](resident.md) · [Model assignments](harnesses.md)

You can keep working in Mattermost while a separate Chrome window opens on the computer running the receiver. The employee can read the starting page or click one registered link. Each request gets a fresh session, which closes after the page has been read. Your own tabs, saved passwords and sign-ins stay in your browser.

## Ask in Rin’s DM

If the operator has registered the Python documentation, send `!profile public python` as a **new top-level post** in the coordinator’s DM. Open its replies and send `!check`. This loads the index without sending the body to a model. Check the path next to each number. Only links found on the current page are listed.

If number 1 is the tutorial, reply to the same post with `!ask [1] Who is this tutorial for?`. For the starting page, omit the number. The reply separates the observed heading and location from the model’s answer. Verify important claims against the source. If a link has disappeared, use `!check` again. Never paste a password, a personal URL or a browser profile into chat.

## Set up the Windows receiver

Install the browser extra in the environment running your receiver. The following PowerShell example uses an installed Google Chrome and the default Ghost Company home. If you use a different home, use that directory for both the receiver and the settings panel.

```powershell
python -m pip install '.[browser]'
$env:GHOSTCO_BROWSER_CHANNEL = 'chrome'
$env:GHOSTCO_PUBLIC_VISIBLE = '1'
$office = Join-Path $HOME '.ghostco'
python -m ghostco.browser --home $office --port 8765
```

From a checkout, run the first command in the repository root. Set both environment variables on the **receiver** as well. Run it in the signed-in desktop session. A container runs its own browser. Without the visible option, the browser is headless. To use the bundled engine, omit the channel setting and run `python -m playwright install chromium`.

Create `browser/sources.json` under the receiver home, using UTF-8 without a byte order mark. Only trusted operators should be able to change this file. Add entries to the existing object if one is already present.

```json
{
  "python": {
    "start": "https://docs.python.org/ja/3/",
    "links": [
      "https://docs.python.org/ja/3/tutorial/index.html",
      "https://docs.python.org/ja/3/library/index.html",
      "https://docs.python.org/ja/3/whatsnew/index.html"
    ]
  }
}
```

1. On that PC, open `http://127.0.0.1:8765/`. Use `admin` and the temporary password printed in the terminal. Keep the terminal private.
2. Expand the public registration list. Check the starting address and every permitted destination. Review the model assignment in `!models` before allowing the page text to be sent to it.
3. Save the public sharing choice. This covers the built-in public example and the registered set. Close the settings process when finished. Keep the receiver running.
4. After editing the file, reopen the panel, review the new list, save again and start a new DM thread. To withdraw permission, revoke public sharing on this PC. Revocation blocks new reads and cannot recall text already sent to a model.

## Limits

- Up to 20 aliases fit in a 32 KiB file. Use a lowercase ASCII letter followed by at most 23 lowercase letters, digits or hyphens. Reserved names include `public`, `work`, `personal`, `all`, `here` and `channel`.
- Each start page can list up to 12 distinct HTTPS links on the same public host. Use exact paths without credentials, ports, query strings, fragments or percent escapes. The link must be present and visible in the starting document.
- Only static HTML up to 2 MiB is accepted. Redirects, browser sign-in, forms, downloads, page scripts and subresource requests are blocked. Pages may look simpler without their styles. Up to 6,000 characters of visible text go to the selected model after permission checks.
- The default `!profile public` still uses the built-in example. The separate Linux account requirements for [private profiles](browser.md#非公開ページ) still apply. Windows public browsing does not enable them.
