# Web demo

The crew screen as a web page, playing two recorded flights: https://kaankuzu1.github.io/cabin-bag-match/

There is no server. `record_flight.py` plays a 3D scene through the real system in real time and keeps the pictures it
showed (heads already blurred) and everything it reported. The page plays that back and keeps the boarding record itself,
so every button works and nothing leaves the browser.

- `record.js` follows the same rules as `src/cabinmatch/record.py`. `tests/test_site.py` plays the same events and
  decisions through both and compares every step.
- `server.js`, `place.js` and `setup.js` replace the files of the same name in `web/`. The rest of the screen is the app's own.

Put it together in an empty folder and open it with any web server:

```bash
uv run python site/build.py site/built
```
