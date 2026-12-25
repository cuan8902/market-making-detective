# Setting up the server

Allow about an hour. Do step 1 before you pay for anything.

## 1. Check the live feed (your laptop, 2 minutes)
```bash
python -m mmd.recorder --check
```
All three feeds and the "side letter" line should say OK. If not, stop and sort that out first.

Then record for a few hours and see who shows up. (On a Mac, `caffeinate -i` stops it going to sleep.)
```bash
caffeinate -i python -m mmd.recorder     # Ctrl + C to stop
python -m mmd.look
```

## 2. Rent a server
- Ubuntu 24.04, 2 processors, **4 GB of memory**, 40 GB of disk or more. Hetzner's CX23 (Cost-Optimized, x86) is about €8 a month including VAT, but it's often sold out in some locations, so try another one.
- Choose a location in the EU. Binance blocks some countries, including the US.
- Add an SSH key when you create it, rather than using a password.

## 3. Install
```bash
ssh root@YOUR_SERVER_IP
git clone https://github.com/cuan8902/market-making-detective.git
cd market-making-detective && bash deploy/setup.sh
```
It starts recording straight away. Check with `journalctl -u detective-recorder -f`. No news is good news: it only prints problems.

## 4. Add your keys
Type these on the server yourself. Don't paste them into a chat, or into any file in this repo.
```bash
nano /etc/detective.env
```
| Line | Where it comes from |
|---|---|
| `ANTHROPIC_API_KEY` | platform.claude.com, then Keys, Create key, "Somewhere else". It starts `sk-ant-` and is shown only once. Turn **auto-reload off** and set a spend limit, as a second safety net |
| `GITHUB_REPO` | `cuan8902/market-making-detective` |
| `GITHUB_PRIVATE_REPO` | `cuan8902/market-making-diary`. Create it first: **Private**, with "Add a README" ticked so it isn't empty |
| `GITHUB_TOKEN` | GitHub, Settings, Developer settings, Fine-grained tokens. **These two repos only**, with "Contents" and "Pull requests" set to read and write |

Check without showing the keys:
```bash
awk -F= '{print $1, (length($2)>0 ? "filled" : "EMPTY")}' /etc/detective.env
```
Never take a screenshot of this file, or of a page showing a key. If you do, delete that key and make a new one.

If the server started partway through a day, pause the first night so the agents don't start on a short day: `systemctl disable --now detective-nightly.timer`, then `systemctl enable --now detective-nightly.timer` the next day.

## 5. Turn on the web page
GitHub repo, Settings, Pages, "Deploy from a branch", `main`, folder `/docs`.

## Every morning
In the **private** repo, `market-making-diary`:
- **`diaries`** has one Word document per agent, newest day first. Click one, then the download button, and it opens in Word.
- **Pull requests** has last night's results. Press **Merge** and the public page updates within 15 minutes. Press **Close** to say no. If you do nothing, nothing is published, and the next night is added to the same request.

Try to answer within a few days. A prediction only counts as dated proof if it's public before its 7-day test ends.

## If something looks wrong
```bash
systemctl status detective-recorder            # is it recording?
journalctl -u detective-nightly --since today  # what did last night's run say?
journalctl -u detective-release -n 20          # was my approval picked up?
systemctl start detective-nightly              # try again (it won't repeat claims)
df -h /                                        # is the disk filling up?
```
