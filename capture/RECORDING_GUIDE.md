# Recording guide for iPhones

How to add your own sessions to the NetScreen dataset. Read it once before your first recording; it takes about 10 minutes, and following it is what keeps everyone's data comparable.

A session is **one phone, one app, at least 10 minutes**, recorded on a Windows laptop that runs a Wi-Fi hotspot. The phone joins that hotspot, so all its traffic passes through the laptop, where `tshark` records it. We keep only the size, direction and timing of each packet; the content is encrypted and never read.

Record **only your own phone**, on the team's hotspot.

## What you need

- **Your iPhone**, with these apps installed and logged in: YouTube, TikTok, Instagram, WhatsApp, Clash Royale. These are exactly the apps already in the dataset; record these six labels and no others.
- **A Windows laptop that is already set up.** The easiest option is a teammate's laptop that has already recorded sessions: bring your phone and record on it. To set up your own laptop, follow [README.md](README.md) (Wireshark with Npcap, then `pip install -r requirements.txt`). Macs have not been tested.
- **About 3 hours** for one full round, spread over a few days if you like (see [How many sessions](#how-many-sessions)).

## Before the first session

### On the iPhone (once)

| Setting | Where | Set to |
|---|---|---|
| iCloud Private Relay | Settings > [your name] > iCloud > Private Relay | Off |
| VPN apps | Settings > VPN | Disconnected |
| Mobile data | Settings > Cellular > Cellular Data | **Off** while recording. Otherwise the iPhone quietly sends some traffic over mobile data and we never see it |
| Automatic app updates | Settings > App Store > App Updates | Off. An update downloading during a session gets labeled as that app |
| Apps | App Store | Update every app you will record **before** you start |
| Hotspot network options | Settings > Wi-Fi > (i) next to the laptop's hotspot | **Low Data Mode** off, **Limit IP Address Tracking** off |

### On the laptop (every time)

1. **No VPN on the laptop.** If Cloudflare WARP is installed, check it is off:

   ```
   warp-cli status
   ```

   It must say `Disconnected`. If not, run `warp-cli disconnect`.

2. **Mobile hotspot on:** Settings > Network & internet > Mobile hotspot. "Share my internet connection from" should be the laptop's normal connection (Wi-Fi or Ethernet). Turn **Power saving** off.
3. **Phone joined to the hotspot.** On that same page the phone appears under connected devices with an IP address like `192.168.137.21`. Write it down; it is your `--phone-ip`. It can change when the phone reconnects, so check it again each time.
4. **Hotspot interface name:**

   ```
   python capture/capture.py --list-ifaces
   ```

   It is one of the `Local Area Connection* <number>` entries. If there are several, `ipconfig` shows which one has the address `192.168.137.1`.
5. **Speed check.** Open fast.com on the phone. It should show **15 Mbit/s or more**. If it shows 1–2 Mbit/s, turn the hotspot off and on again and test again. A slow link makes every app look alike.

## Names you must use

| Field | Value |
|---|---|
| `--device` | Your first name and phone, lowercase, for example `yusuf-iphone`. **Always the same.** |
| `--labels-csv` | Your own label file, `data/labels_<firstname>.csv`, for example `data/labels_yusuf.csv`. Never write into someone else's. |
| `--minutes` | `10` or more (longer is better) |
| `--label` | One of the labels below, spelled exactly |
| `--condition` | `plain`, `doh` or `vpn` (see [Conditions](#conditions)) |

## What to do in each app

Close every app on the phone (swipe them all away) before each session. Start the command first. When it prints `Open the app now`, open the app and use it until the script stops.

| `--label` | What to do for the whole session | `--notes` |
|---|---|---|
| `youtube` | Mostly watch videos; now and then search or pick the next one | `videos + browsing` |
| `tiktok` | Scroll the For You feed and watch | `for you feed` |
| `instagram` | Mix the feed, Reels and stories (roughly 40 / 40 / 20 % of the time). No DMs, no posting | `feed + reels` |
| `messaging` | WhatsApp: text with someone, send 2–3 photos and a voice message, maybe one short video. No calls | `whatsapp` |
| `gaming` | **Clash Royale**, the game everyone uses. Be in battles as much as possible; idling in the menu sends almost nothing | `clash royale` |
| `idle` | Lock the phone and do not touch it. Notifications are fine; do not open them | `screen off` |

## The command

Change only `--label`, `--notes` and `--condition` between sessions:

```
python capture/capture.py --iface "Local Area Connection* 12" --label youtube --condition plain --device yusuf-iphone --phone-ip 192.168.137.21 --minutes 10 --notes "videos + browsing" --labels-csv data/labels_yusuf.csv
```

Record **one phone at a time**. Two phones on one laptop hotspot share its bandwidth and slow each other down.

## During the session

- **Only the one app.** No switching to other apps, no answering calls, no checking notifications. A forgotten app in the background (we once had LinkedIn open) also counts: close everything first.
- **Keep the phone near the laptop**, and do not let it lock during app sessions (except `idle`).
- **Do not use the laptop for downloads or video** while recording; it shares the same connection.
- **Interrupted?** If you got a call, opened another app, or stopped the script early with Ctrl+C, delete the session (see below) and record it again. The script logs a row even when stopped early.
- **Every few sessions,** check fast.com on the phone again (not while recording). If it dropped to 1–2 Mbit/s, restart the hotspot.

## Conditions

The research question is how each detection method holds up when DNS is encrypted or a VPN is on, so we need sessions in all three conditions. Both encrypted conditions can be done with Cloudflare's free **1.1.1.1** app on the iPhone. This is the app on the **phone**; WARP on the **laptop** must stay off.

| `--condition` | Phone setup |
|---|---|
| `plain` | No VPN, no DNS app. The setup above |
| `doh` | 1.1.1.1 app in **1.1.1.1** mode, DNS protocol **HTTPS**. Only DNS is encrypted |
| `vpn` | 1.1.1.1 app in **1.1.1.1 with WARP** mode. All traffic goes through one encrypted tunnel |

Before a `doh` or `vpn` session, check fast.com again: the speed should still be well above a few Mbit/s. Afterwards, turn the 1.1.1.1 app off again before any `plain` session.

## Is the session good?

The script prints `Saved X MB in 601 s`. Rough sizes for 10 minutes in `plain` (scale up for longer sessions):

| App | Expected |
|---|---|
| YouTube | 120–360 MB |
| TikTok | 80–400 MB |
| Instagram | 100–240 MB |
| WhatsApp | 20–80 MB (more if you send videos) |
| Clash Royale | 2–6 MB |
| Idle | 0.4–1.2 MB |

Far below the range usually means something went wrong: you were in the game menu instead of a battle, the phone was on mobile data, or another app was downloading. Delete the session and record it again:

```
python -c "import pandas as pd,os;p='data/labels_yusuf.csv';d=pd.read_csv(p,dtype=str,keep_default_na=False);f=d.iloc[-1]['file'];print('removing',f);os.remove('data/raw/'+f);d.iloc[:-1].to_csv(p,index=False,lineterminator='\r\n')"
```

This removes the **last** session only (its file and its row). Check that the name it prints is the one you meant, and run it once per bad session.

## How many sessions

One round per new iPhone, the same 6 apps as the rest of the dataset: `youtube`, `tiktok`, `instagram`, `messaging`, `gaming`, `idle`.

| Condition | Sessions per app | Sessions | Time at 10 min each |
|---|---|---|---|
| `plain` | 2 | 12 | 2 h |
| `doh` | 1 | 6 | 1 h |
| `vpn` | 1 | 6 | 1 h |

Sessions longer than 10 minutes are welcome; the time scales up accordingly.

Record the same app on different days or times if you can; it gives the model more variety.

## Sharing your data

1. **Recordings, on your own Google Drive.** Do not put them on GitHub: a 10-minute recording is 100–360 MB, GitHub refuses files over 100 MB, and `.gitignore` keeps `.pcapng` files out on purpose.
   1. In your own Google Drive, make a folder named `NetScreen data <firstname>`, for example `NetScreen data yusuf`.
   2. Upload all your `.pcapng` files from `data/raw/` into it, plus your `data/labels_<firstname>.csv`.
   3. Share the folder with Asmar (Share > add her e-mail > Viewer is enough) and send her the link. She collects everything in the team's dataset folder.
2. **Labels:** commit your label file:

   ```
   git add data/labels_yusuf.csv
   ```

   ```
   git commit -m "Add yusuf-iphone sessions"
   ```

   ```
   git pull
   ```

   ```
   git push
   ```

3. Post in the team chat what you recorded: how many sessions, which conditions, anything unusual.
