import json
import logging
import os
import threading
import time
from pathlib import Path

import chess
import chess.engine
import requests
import yaml


ROOT = Path(__file__).resolve().parent
CONFIG_PATH = ROOT / "config.yml"
LOG = logging.getLogger("trial-expired-bot")


def load_config():
    with CONFIG_PATH.open(encoding="utf-8") as config_file:
        config = yaml.safe_load(config_file)
    if not isinstance(config, dict):
        raise ValueError(f"{CONFIG_PATH} must contain a YAML mapping")
    return config


def api_request(base_url, token, method, path, **kwargs):
    response = requests.request(
        method,
        f"{base_url.rstrip('/')}/{path.lstrip('/')}",
        headers={"Authorization": f"Bearer {token}"},
        timeout=30,
        **kwargs,
    )
    response.raise_for_status()
    if response.content:
        return response.json()
    return None


def choose_move(engine, board, config):
    trial = config["trial"]
    move_time = config["engine"]["max_move_time_seconds"]
    if board.fullmove_number <= trial["max_full_moves"]:
        engine.configure({"Skill Level": 20})
        limit = chess.engine.Limit(time=move_time)
    else:
        engine.configure({"Skill Level": trial["expired_skill_level"]})
        limit = chess.engine.Limit(time=move_time, depth=trial["expired_depth"])

    move = engine.play(board, limit).move
    if move is None or move not in board.legal_moves:
        raise RuntimeError("Stockfish did not return a legal move")
    return move


def player_matches_account(player, account_id):
    return any(
        isinstance(player.get(field), str)
        and player[field].casefold() == account_id.casefold()
        for field in ("id", "username", "name")
    )


def board_from_game(game, state):
    initial_fen = game.get("initialFen", "startpos")
    board = chess.Board() if initial_fen == "startpos" else chess.Board(initial_fen)
    for move in state.get("moves", "").split():
        board.push_uci(move)
    return board


def post_chat(base_url, token, game_id, text):
    api_request(
        base_url,
        token,
        "POST",
        f"/api/bot/game/{game_id}/chat",
        data={"room": "player", "text": text},
    )


def run_game(game_id, bot_id, config, token):
    base_url = config["lichess"]["api_url"]
    engine_path = ROOT / config["engine"]["path"]
    warning_sent = False

    try:
        with chess.engine.SimpleEngine.popen_uci(str(engine_path)) as engine:
            engine.configure(
                {
                    "Threads": config["engine"]["threads"],
                    "Hash": config["engine"]["hash_mb"],
                }
            )
            with requests.get(
                f"{base_url.rstrip('/')}/api/bot/game/stream/{game_id}",
                headers={"Authorization": f"Bearer {token}"},
                stream=True,
                timeout=(10, None),
            ) as response:
                response.raise_for_status()
                game = None
                bot_color = None
                for line in response.iter_lines():
                    if not line:
                        continue
                    event = json.loads(line)
                    if event["type"] == "gameFull":
                        game = event
                        if game.get("variant", {}).get("key") != "standard":
                            raise ValueError(f"Game {game_id} is not standard chess")
                        if player_matches_account(game.get("white") or {}, bot_id):
                            bot_color = chess.WHITE
                        elif player_matches_account(game.get("black") or {}, bot_id):
                            bot_color = chess.BLACK
                        else:
                            raise ValueError(f"Bot is not a player in game {game_id}")
                        state = game["state"]
                    elif event["type"] == "gameState":
                        if game is None:
                            raise ValueError(f"Game state arrived before gameFull for {game_id}")
                        state = event
                    else:
                        continue

                    if state.get("status") != "started":
                        continue
                    board = board_from_game(game, state)
                    if board.is_game_over() or board.turn != bot_color:
                        continue

                    if (
                        not warning_sent
                        and board.fullmove_number > config["trial"]["max_full_moves"]
                    ):
                        post_chat(
                            base_url,
                            token,
                            game_id,
                            config["trial"]["warning_message"],
                        )
                        warning_sent = True

                    move = choose_move(engine, board, config)
                    api_request(
                        base_url,
                        token,
                        "POST",
                        f"/api/bot/game/{game_id}/move/{move.uci()}",
                    )
    except (
        chess.engine.EngineError,
        chess.IllegalMoveError,
        KeyError,
        OSError,
        requests.RequestException,
        RuntimeError,
        ValueError,
    ):
        LOG.exception("Game %s stopped due to an error", game_id)


def run_event_stream(bot_id, config, token):
    base_url = config["lichess"]["api_url"]
    active_games = set()
    games_lock = threading.Lock()

    while True:
        try:
            with requests.get(
                f"{base_url.rstrip('/')}/api/stream/event",
                headers={"Authorization": f"Bearer {token}"},
                stream=True,
                timeout=(10, None),
            ) as response:
                response.raise_for_status()
                for line in response.iter_lines():
                    if not line:
                        continue
                    event = json.loads(line)
                    if event.get("type") == "challenge":
                        challenge = event["challenge"]
                        if (
                            config["lichess"]["accept_standard_challenges"]
                            and (challenge.get("variant") or {}).get("key") == "standard"
                        ):
                            api_request(
                                base_url,
                                token,
                                "POST",
                                f"/api/challenge/{challenge['id']}/accept",
                            )
                    elif event.get("type") == "gameStart":
                        game_id = event["game"]["id"]
                        with games_lock:
                            if game_id in active_games:
                                continue
                            active_games.add(game_id)

                        def game_worker(current_game_id=game_id):
                            try:
                                run_game(current_game_id, bot_id, config, token)
                            finally:
                                with games_lock:
                                    active_games.discard(current_game_id)

                        threading.Thread(target=game_worker, daemon=True).start()
        except requests.HTTPError as error:
            if error.response is not None and error.response.status_code in (401, 403):
                raise
            LOG.exception("Lichess event stream returned an HTTP error; reconnecting")
        except requests.RequestException:
            LOG.exception("Lichess event stream disconnected; reconnecting")
        time.sleep(2)


def main():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )
    config = load_config()
    token_name = config["lichess"]["token_env"]
    token = os.environ.get(token_name)
    if not token:
        raise RuntimeError(f"Environment variable {token_name} is not set")

    account = api_request(config["lichess"]["api_url"], token, "GET", "/api/account")
    bot_id = account["id"]
    LOG.info("Authenticated with Lichess as %s", bot_id)
    run_event_stream(bot_id, config, token)


if __name__ == "__main__":
    main()
