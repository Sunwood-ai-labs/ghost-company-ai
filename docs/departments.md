# Switching departments

[日本語](departments.ja.md)

1. In Mattermost Web, open your company’s team. Choose **Company → Departments**. On narrow screens, start with **Ghost**.
2. Under **Your departments**, check the channel name and choose **Switch**. If prompted, choose **Cancel** to finish your message or **Switch** to leave the draft in the original room.
3. Check the destination before opening a case or sending a message. Only registered private channels you belong to and can read appear here. For a missing department, ask the administrator to check registration and invite you in Mattermost.

## Organize your Mattermost sidebar

In a persistent workspace, sign in with your own account. Open the **+** menu in the channel sidebar, choose **Create New Category** and name it **Departments**. Repeat for **Company-wide** and **Projects**. Drag the category headings into the order you prefer, then drag channels from **Channels** into each group. Leave your favorites and other categories in place.

This changes only your sidebar for this team. Moving a channel does not register a department, invite anyone or grant access.

The disposable Komorebi Works lab creates these categories once during setup for the CEO and each of the four employees. Each account gets Japanese or English labels and only the rooms it already belongs to. Setup stops for an account if it finds a custom category or a room it would need to move out of Favorites.

## What stays in each room

- In **Calendar** or **Schedule**, choose **My plans in this department** before adding a plan. **Personal** covers your plans across rooms. Both views are private to you. Saving a plan sends no request.
- Open [Drive](drive.md) in the intended channel. Sales and Design can each have a separate `brief.md`. Check the room, folder and version before using it. Saving changed content under the same name in the same folder and room creates a new version.
- For cross-department work, use a separate project channel. Share only the agreed decision, owner, deadline and a summary cleared for everyone there. Keep internal estimates and source files in the originating department. Keep approval codes and execution logs in the owner’s Bot DM.

## Register a department

Use one Mattermost team per company. Register existing private department channels only. Leave company information, all-hands and joint project channels unregistered, even when private.

1. Have a system administrator [install and enable the server plugin](drive.md) using the [build instructions](drive-build.md). Build the Web and server components from the same source with department support and package with `ghostco plugin --server`. The Web-only package cannot load the directory.
2. As a team or system administrator with permission to manage the team, join the team and the private channel and confirm you can read it.
3. Open **Company → Departments → Other private channels**. Check the channel handle, choose **Register** and confirm it appears under **Your departments**. Configure [Bot request handling](office.md) separately.

**Remove → Confirm removal** hides the department from everyone’s list. The channel, membership, files and saved plans remain. Register the same channel again to reopen department plans. To revoke file access, remove the member in Mattermost and check they cannot fetch the file again. Copies already downloaded remain.

Personal plans use the signed-in member’s Mattermost preferences. Removing access to a channel closes the current view once the Web App receives the update. It does not erase a member’s own private notes. A membership change and a preferences write cannot be committed together. If they overlap, a save to that member’s original department category may succeed even if the final check reports a change.

## If a change fails

Choose **Reload** and check the latest list before repeating a change. If the destination changed, select it again. For access errors, check team and channel membership, read access and management permission. If the directory still fails to load, verify the HTTPS site, sign-in and enabled server plugin. If a plan save was uncertain, reopen the same scope and check for the plan before adding it again.
