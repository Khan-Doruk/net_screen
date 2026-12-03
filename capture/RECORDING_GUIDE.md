# Recording guide for iPhones

How to add your own sessions to the NetScreen dataset. Read it once before your first recording; it takes about 10 minutes, and following it is what keeps everyone's data comparable.

A session is **one phone, one app, 5 minutes**, recorded on a Windows laptop that runs a Wi-Fi hotspot. The phone joins that hotspot, so all its traffic passes through the laptop, where `tshark` records it. We keep only the size, direction and timing of each packet; the content is encrypted and never read.

Record **only your own phone**, on the team's hotspot.

## What you need

- **Your iPhone**, with these apps installed and logged in: YouTube, TikTok, Instagram, WhatsApp, Clash Royale. Netflix too, if you have an account.
- **A Windows laptop that is already set up.** The easiest option is a teammate's laptop that has already recorded sessions: bring your phone and record on it. To set up your own laptop, follow [README.md](README.md) (Wireshark with Npcap, then `pip install -r requirements.txt`). Macs have not been tested.
- **About 1.5 hours** for one full round (see [How many sessions](#how-many-sessions)).

## Before the first session

### On the iPhone (once)

| Setting | Where | Set to |
|---|---|---|
| iCloud Private Relay | Settings > [your name] > iCloud > Private Relay | Off |
| VPN apps | Settings > VPN | Disconnected |
| Mobile data | Settings > Cellular > Cellular Data | **Off** while recording. Otherwise the iPhone quietly sends some traffic over mobile data and we never see it |
| Automatic app updates | Settings > App Store > App Updates | Off. An update downloading during a session gets labeled as that app |
| Apps | App Store | Update every app you will record **before** you start |

### On the laptop (every time)

1. **No VPN on the laptop.** If Cloudflare WARP is installed, check it is off:

   ```
   warp-cli status
   ```

   It must say `Disconnected`. If not, run `warp-cli disconnect`.

2. **Mobile hotspot on:** Settings > Network & internet > Mobile hotspot. "Share my internet connection from" should be the laptop's normal connection (Wi-Fi or Ethernet). Turn **Power saving** off.
3. **Phone joined to the hotspot.** On that same page the phone appears under connected devices with an IP address like `192.168.137.21`. Write it down; it is your `--phone-ip`.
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
| `--minutes` | `5` |
| `--label` | One of the labels below, spelled exactly |
| `--condition` | `plain`, `doh` or `vpn` (see [Conditions](#conditions)) |

## What to do in each app

Close every app on the phone (swipe them all away) before each session. Start the command first. When it prints `Open the app now`, open the app and use it for the full 5 minutes.

| `--label` | What to do for 5 minutes | `--notes` |
|---|---|---|
| `youtube` | Mostly watch videos; now and then search or pick the next one | `videos + browsing` |
| `tiktok` | Scroll the For You feed and watch | `for you feed` |
| `instagram` | Mix the feed (~2 min), Reels (~2 min) and stories (~1 min). No DMs, no posting | `feed + reels` |
| `messaging` | WhatsApp: text with someone, send 2–3 photos and a voice message, maybe one short video. No calls | `whatsapp` |
| `gaming` | **Clash Royale**, the game everyone uses. Be in battles as much as possible; idling in the menu sends almost nothing | `clash royale` |
| `idle` | Lock the phone and do not touch it. Notifications are fine; do not open them | `screen off` |
| `netflix` | Watch a series or film (only if you have an account) | `series` |
| `videocall` | A WhatsApp video call with someone, camera on. Start the recording first, then the call | `whatsapp video` |

## The command

Change only `--label`, `--notes` and `--condition` between sessions:

```
python capture/capture.py --iface "Local Area Connection* 12" --label youtube --condition plain --device yusuf-iphone --phone-ip 192.168.137.21 --minutes 5 --notes "videos + browsing" --labels-csv data/labels_yusuf.csv
```

Record **one phone at a time**. Two phones on one laptop hotspot share its bandwidth and slow each other down.

## Conditions

The research question is how each detection method holds up when DNS is encrypted or a VPN is on, so we need sessions in all three conditions. Both encrypted conditions can be done with Cloudflare's free **1.1.1.1** app on the iPhone. This is the app on the **phone**; WARP on the **laptop** must stay off.

| `--condition` | Phone setup |
|---|---|
| `plain` | No VPN, no DNS app. The setup above |
| `doh` | 1.1.1.1 app in **1.1.1.1** mode, DNS protocol **HTTPS**. Only DNS is encrypted |
| `vpn` | 1.1.1.1 app in **1.1.1.1 with WARP** mode. All traffic goes through one encrypted tunnel |

Before a `doh` or `vpn` session, check fast.com again: the speed should still be well above a few Mbit/s. Afterwards, turn the 1.1.1.1 app off again before any `plain` session.

## Is the session good?

The script prints `Saved X MB in 301 s`. Rough sizes for 5 minutes in `plain`:

| App | Expected |
|---|---|
| YouTube | 60–180 MB |
| TikTok | 40–120 MB |
| Instagram | 50–120 MB |
| WhatsApp | 10–40 MB (more if you send videos) |
| Clash Royale | 1–3 MB |
| Idle | 0.2–0.6 MB |

Far below the range usually means something went wrong: you were in the game menu instead of a battle, the phone was on mobile data, or another app was downloading. Delete the session and record it again:

```
python -c "import pandas as pd,os;p='data/labels_yusuf.csv';d=pd.read_csv(p,dtype=str,keep_default_na=False);f=d.iloc[-1]['file'];print('removing',f);os.remove('data/raw/'+f);d.iloc[:-1].to_csv(p,index=False,lineterminator='\r\n')"
```

This removes the **last** session only (its file and its row). Check that the name it prints is the one you meant, and run it once per bad session.

## How many sessions

One round per new iPhone (6 apps; Netflix and video call if you can):

| Condition | Sessions per app | Sessions | Time |
|---|---|---|---|
| `plain` | 2 | 12 | 1 h |
| `doh` | 1 | 6 | 30 min |
| `vpn` | 1 | 6 | 30 min |

Record the same app on different days or times if you can; it gives the model more variety.

## Sharing your data

1. **Recordings:** upload the `.pcapng` files from `data/raw/` to the shared Drive folder **NetScreen data / raw**. Ask Asmar for access if you do not have it. They are too large for GitHub.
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

   Also drop a copy into the Drive folder, next to the other `labels_*.csv` files.
3. Post in the team chat what you recorded: how many sessions, which conditions, anything unusual.
