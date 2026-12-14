# Chess Coach

A lightweight chess website that runs on your own computer. The board takes the
right two-thirds of the screen. The left third shows the AI explaining each
move. Famous moves, tactics and openings are linked to YouTube videos.

- **No dependencies.** It uses only the Python standard library (Python 3.7 or newer).
- **The AI works offline.** The engine runs on your machine. The page is only
  allowed to talk to the local server: a strict Content-Security-Policy blocks
  every other connection. The Internet is used only when you click a YouTube link.
- **Fast on slow connections.** The whole page is one file of about 5 KB gzipped,
  with no images, fonts or frameworks. Each move sends about 1–2 KB.

## Run it

```bash
cd chess-coach
python3 server.py
```

Your browser opens at http://localhost:8000. Pick **Play White** (you move
first) or **Play Black** (the AI moves first). Click or drag pieces to move.

Options:

```bash
python3 server.py --port 9000        # use another port
python3 server.py --no-browser       # don't open a tab automatically
python3 server.py --host 0.0.0.0     # let phones/laptops on your network play too
```

## What the AI explains

After every AI move, the AI writes a first-person note in the text panel. The
note covers what the move does (develop, castle, capture, escape an attack),
any tactic it creates, and how the AI rates the position. It also says which
reply it expects from you. Your own moves get a short note too, including a
warning if you leave a piece hanging.

Terms that are detected and linked to YouTube:

| Kind | Terms |
|---|---|
| Special moves | castling, en passant, pawn promotion, underpromotion |
| Tactics | fork, royal fork, pin, absolute pin, skewer, discovered attack, discovered check, double check, sacrifice, hanging piece |
| Checkmates | checkmate, back-rank mate, smothered mate, Scholar's Mate, Fool's Mate, forced checkmate |
| Ideas | development, control of the center, fianchetto, passed pawn, trade |
| Draws | stalemate, threefold repetition, fifty-move rule, insufficient material |
| Openings | 50+ named lines (Italian Game, Ruy Lopez, Sicilian Najdorf, Queen's Gambit, London System, King's Indian, Caro-Kann, French, Fried Liver, Stafford Gambit…) |

The AI also plays the sound lines from this list as its opening book, so it
plays real, named openings. It never plays trappy gambits like the Stafford.

## Files

| File | What it does |
|---|---|
| `server.py` | Local web server and JSON API (`POST /api/play`). It holds no state between requests, so several people can play at once. |
| `engine.py` | Chess rules and AI: legal moves, check/mate/draws, alpha-beta search. |
| `explain.py` | Turns moves into explanations; holds the term → YouTube table and the opening list. |
| `static/index.html` | The whole web page (HTML + CSS + JS inline). |

## Customizing

- **Link one specific video instead of a YouTube search:** in `explain.py`,
  replace the search text in `TERMS` with a full URL, for example
  `'fork': ('fork', 'https://www.youtube.com/watch?v=VIDEO_ID')`. For an
  opening, add it to `OPENING_VIDEOS`.
- **Add an opening:** add a line to `OPENINGS` in `explain.py` (moves in UCI
  form, such as `e2e4 e7e5`). Set the last value to `True` if the AI may play it.
- **AI strength:** the Easy/Normal/Hard settings are in `LEVELS` in `server.py`
  (search depth, seconds per move, randomness).
- **Put the board on the left:** in `static/index.html`, change
  `grid-template-columns:1fr 2fr` to `2fr 1fr` and add `order:-1` to `#main`.
- **Phones held upright** show the board on top and the text below it.

## API

```
POST /api/play
{"moves": ["e2e4", "e7e5"], "ai": "b", "level": 2, "go": true, "explain": true}
```

The response includes the board (a 64-character string, a8→h1), the legal moves,
the last move, the square of a king in check, and the FEN. It also includes
`user` (an explanation of your last move), `ai` (the AI's move and its
explanation) and `over` (the result, if the game has ended).
