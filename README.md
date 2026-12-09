# TrialExpired-bot

A Lichess bot that plays with Stockfish 19 at full skill for the first 20 full
moves. From full move 21 onward, it announces the trial expiry and plays at
Stockfish Skill Level 0 and depth 1, approximately 800-1000 Elo.

## Setup

The Stockfish 19 Linux x86-64 universal binary is in `engines/stockfish/`.
To recreate it, download the official
[Stockfish 19 release asset](https://github.com/official-stockfish/Stockfish/releases/download/sf_19/stockfish-linux-x86-64-universal.tar.gz)
and extract it into `engines/`.

Create the Python environment and install dependencies:

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
```

Set `LICHESS_TOKEN` in the same terminal used to start the bot. To enter it
without echoing it to the terminal:

```sh
read -rsp "Lichess token: " LICHESS_TOKEN; echo
export LICHESS_TOKEN
```

The account must be upgraded to a BOT account before the bot API can connect.
After setting the token, run the upgrade request and verify it returns HTTP
200:

```sh
curl --silent --show-error --fail-with-body -X POST \
  'https://lichess.org/api/bot/account/upgrade' \
  -H "Authorization: Bearer $LICHESS_TOKEN" \
  -w '\nHTTP_STATUS:%{http_code}\n'
```

Start the bot:

```sh
python bot.py
```

`config.yml` points at the extracted engine and names the environment variable
that supplies the token. Do not put the token in the config file.

## Behavior

The bot automatically accepts all standard-chess challenges, regardless of
time control or rating. It uses Stockfish Skill Level 20 through full move 20.
From full move 21 onward, it sends the configured player-chat warning once per
game, then uses Skill Level 0 and depth 1, approximately 800-1000 Elo. Both modes have a 0.5-second
per-move search limit, independent of the Lichess time control.
