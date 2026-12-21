# Uma Legacy Optimizer Documentation

The Uma Legacy Optimizer is a Python CLI and browser dashboard for evaluating
inheritance sparks, support decks, and account-wide Team Trials rosters from
`umadump` exports.

- **[Launch Interactive Web UI (Client-Side Pyodide)](app/)**: run the
  optimizer directly in your browser from your `umadump` JSONs (nothing is
  uploaded), or pair it with `web_server.py` locally for `master.mdb` and live
  `uma.moe` borrows.
- [Strategy and scoring reference](STRATEGIES/): scoring terms, roster selection,
  support deck templates, and mode-specific constraints.
- [Release and maintenance guide](RELEASING/): smoke tests, versioned releases,
  checksum assets, and game-data updates.
- [Project README](https://github.com/stellarica/uma-legacy-optimizer#readme):
  installation, data setup, examples, and CLI flags.

The optimizer supports Grand Masters Team Trials (TT6), Champions Meeting
aces and parent-farming runs (`--goal parent`), Grand Masters debuff builds,
and Trackblazer fan farming.
