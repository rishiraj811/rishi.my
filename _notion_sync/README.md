# Notion publishing

This optional publisher reads the **rishi.my — Writing** Notion database and writes Jekyll Markdown into the existing `_thought`, `_life`, and `_matter` collections. Pages CMS continues to work. The site remains a static GitHub Pages site.

## One-time setup

1. Create a Notion internal connection with read-content permission. In Notion, open the writing database's **••• → Connections** menu and add that connection. See <https://www.notion.com/help/create-integrations-with-the-notion-api>.
2. In GitHub repository **Settings → Secrets and variables → Actions**, add a repository secret named `NOTION_TOKEN` whose value is the internal connection's token. Never commit or paste the token into an issue or chat.
3. Merge the setup into `main`. On the **Actions → Publish from Notion** page, run the workflow manually once; subsequent runs are scheduled approximately every 30 minutes. GitHub scheduled runs can be delayed. The workflow explicitly requests a Pages build after commits, because a commit made by `GITHUB_TOKEN` does not normally trigger another workflow.
4. Confirm the workflow finishes successfully and verify the article on the live site. A manual run requests a Pages build even when nothing changed.

## Writing

Create a page in the database and set **Title**, **Section** (`thought`, `life`, or `matter`), **Date**, **Slug** (lowercase words separated by hyphens), and **Status** (`Published`). Write inside the page. An optional **Project link** is used for matter entries. Drafts are ignored. Only put content you intend to publish in a Published page: the repository is public.

The publisher supports paragraphs, headings, lists, to-dos, quotes, dividers, code, and images. Image captions are used as alt text and a short caption. PNG, JPEG, GIF and WebP images up to 15 MB are copied into `/media`. Unsupported blocks or inline mentions/equations fail the run rather than silently dropping content. Check the Actions log if an entry is missing.

After publication, do not change the Section, Date, or Slug: they determine the file path and URL. To change them, move the corresponding Markdown file manually and then update the fields. Existing files without a matching `notion_id` are never overwritten. Avoid editing Notion-managed files in Pages CMS; the next sync will replace those changes.

**Unpublishing is manual:** moving a page back to Draft, archiving, or deleting it in Notion does not remove an already published file. Delete the corresponding Markdown file in GitHub/Pages CMS to remove the entry. Old copied images may remain in `/media` and Git history. A deleted or changed public post may still exist in Git history or caches.

Local safety checks: `python3 -m unittest discover -s _notion_sync -p 'test_*.py'`.
