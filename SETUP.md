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
- Ubuntu 24.04, 2 processors, **4 GB of memory**, 40 GB of disk or more.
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
| `ANTHROPIC_API_KEY` | platform.claude.com. Set a monthly spending limit there too, as a second safety net |
| `GITHUB_REPO` | `cuan8902/market-making-detective` |
| `GITHUB_TOKEN` | GitHub, Settings, Developer settings, Fine-grained tokens. **This repo only**, with "Contents" and "Pull requests" set to read and write |

## 5. Turn on the web page
GitHub repo, Settings, Pages, "Deploy from a branch", `main`, folder `/docs`.

## Every morning
You get a pull request with last night's results. Read it, then press **Merge** to publish or **Close** to say no.

## If something looks wrong
```bash
systemctl status detective-recorder            # is it recording?
journalctl -u detective-nightly --since today  # what did last night's run say?
systemctl start detective-nightly              # try again (it won't repeat claims)
df -h /                                        # is the disk filling up?
```
