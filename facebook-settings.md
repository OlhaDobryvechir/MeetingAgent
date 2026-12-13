# Facebook (Meta) settings

What you set up on the Facebook side so the bot can receive comments from your page and answer them in Messenger.
Steps marked **(automatic)** are done from the admin UI (**Admin → Facebook bot**). Everything else is done by hand at
<https://developers.facebook.com/apps/>.

## 1. Create a Meta app
1. Go to <https://developers.facebook.com/apps/> → **Create app**.
2. Use case: **Other** → app type **Business** (or, in the newer flow, choose the use cases *“Engage with customers on Messenger from Meta”* and *“Manage everything on your Page”*).
3. Connect it to your Business portfolio if asked.

## 2. Copy the app credentials to `.env`
App Dashboard → **App settings → Basic**:
| `.env` variable | Where |
|---|---|
| `META_APP_ID` | App ID |
| `META_APP_SECRET` | App secret (click **Show**) |
| `WEBHOOK_VERIFY_TOKEN` | Any random string you make up (for example `python -c "import secrets;print(secrets.token_urlsafe(24))"`) |
| `PUBLIC_BASE_URL` | Public **https** address of this server, without a trailing slash (for local testing, see `ngrok-settings.md`) |
| `META_GRAPH_VERSION` | Graph API version, default `v23.0`. Use the version shown in App Dashboard → App settings → Advanced → *Upgrade API version*. |

On the same **Basic** page also fill in **Privacy Policy URL**, **App icon** and **Category**: needed to switch the app to Live.

Restart the server after changing `.env`.

## 3. Add products
In the App Dashboard add:
- **Facebook Login for Business** (or **Facebook Login**): needed for the “Connect with Facebook” button.
- **Messenger**: needed to send private replies.
- **Webhooks**: comes with Messenger. Nothing to fill in by hand; see step 5.

## 4. Allow the OAuth redirect
**Facebook Login (for Business) → Settings → Valid OAuth Redirect URIs**, add:
```
https://<PUBLIC_BASE_URL>/facebook/callback
```
The exact value is shown in the admin UI (the “OAuth redirect URI” line). Keep **Client OAuth login** and **Web OAuth login** on.
If `PUBLIC_BASE_URL` is not set, the server uses the address you opened it with (for example `http://localhost:5000/facebook/callback`).
Meta accepts `http://localhost` redirects only while the app is in Development mode.

## 5. Connect the page and the webhook **(automatic)**
In **Admin → Facebook bot → 1. Facebook connection**:
1. **Connect with Facebook**: log in as a page admin, select your page, and accept these permissions:
   `pages_show_list`, `pages_manage_metadata`, `pages_read_engagement`, `pages_read_user_content`, `pages_messaging`.
   You return to the admin page. The page access token is stored on the server in `data/bot.db`; it does not expire.
   If you manage several pages, choose one in the list.
2. The page is **subscribed to the app for `feed` events** (the comments) automatically. If not, click **Subscribe page to comments**.
3. Click **Register webhook in the app**. This sets the app’s webhook for **Page** objects: callback `PUBLIC_BASE_URL/webhooks`,
   verify token `WEBHOOK_VERIFY_TOKEN`, field `feed`. The server must be reachable at that URL at this moment, because Meta checks it right away.

   By hand instead: App Dashboard → **Webhooks** → choose **Page** → **Subscribe to this object** → Callback URL `https://<PUBLIC_BASE_URL>/webhooks`,
   Verify token = `WEBHOOK_VERIFY_TOKEN` → **Verify and save** → subscribe to the **feed** field.

Manual alternative to step 5.1: in Graph API Explorer, get a **Page** access token with the permissions above, extend it,
and put `FB_PAGE_ID`, `FB_PAGE_NAME`, `FB_PAGE_ACCESS_TOKEN` into `.env`. A page connected in the admin UI wins over `.env`.

## 6. Messenger settings on the page
- Page → **Settings → Privacy → Messaging** (or Meta Business Suite → Inbox settings): allow people to message the page.
- Only one Messenger app can be the page’s **Primary Receiver** (Messenger → Settings → *Handover protocol*). Comments don’t need it, but if
  another chat tool owns the conversations, set this app as primary or keep the other tool aware.

## 7. Development mode vs Live
- In **Development** mode the app works only with people who have a role on the app (App roles → Roles: admins, developers, testers).
  Test with such an account: comment on your page’s post, then check **6. Recent comments** in the admin UI.
- To answer **all** commenters:
  1. **App Review → Permissions and features**: request **Advanced Access** for `pages_messaging`, `pages_manage_metadata`,
     `pages_read_engagement`, `pages_read_user_content` (and `pages_show_list`). You need a screencast of the flow: a comment, then the Messenger reply.
  2. Complete **Business verification** (Business settings → Security center) if Meta asks for it.
  3. Switch the app to **Live** (top of the App Dashboard).

## 8. Messenger rules to keep in mind
- A private reply can be sent **once per comment**, within **7 days** of the comment. The bot remembers handled comments and never replies twice.
- After the private reply, the person must answer before the page can send more messages (then the 24-hour messaging window applies).
- Only top-level and reply comments made by people count; the page’s own comments are ignored.

## Checklist
- [ ] App created; App ID, secret, verify token, public URL in `.env`
- [ ] Facebook Login, Messenger, Webhooks products added
- [ ] OAuth redirect URI added
- [ ] “Connect with Facebook” done; page subscribed to `feed`
- [ ] Webhook registered (green line in the admin UI)
- [ ] Tested with an app-role account in **Dry run**, then switched to **Live**
- [ ] App Review (Advanced Access) and Live mode for the public
