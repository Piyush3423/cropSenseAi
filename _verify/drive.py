"""Drive the real CropAI UI via the Chrome DevTools Protocol to verify the
two fixes: (1) Data Exploration search, (2) predictions appearing on the
dashboard's Latest Predictions. Saves screenshots into _verify/."""
import base64, json, subprocess, time, urllib.request, os, signal

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 9222

import websocket  # websocket-client


class CDP:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, max_size=None)
        self.id = 0

    def send(self, method, **params):
        self.id += 1
        mid = self.id
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    def evaluate(self, expr):
        r = self.send("Runtime.evaluate", expression=expr, returnByValue=True,
                      awaitPromise=True)
        return r.get("result", {}).get("value")

    def navigate(self, url):
        self.send("Page.navigate", url=url)

    def goto(self, hashname, wait_js, timeout=12):
        """Full reload to a section (cache-busting query so the SPA re-inits with
        the right hash), then poll until wait_js returns true."""
        self.navigate(f"http://localhost:5000/?v={int(time.time()*1000)}#{hashname}")
        end = time.time() + timeout
        while time.time() < end:
            time.sleep(0.4)
            try:
                if self.evaluate(wait_js):
                    time.sleep(0.8)  # let hydration + reveal settle
                    return True
            except Exception:
                pass
        return False

    def screenshot(self, path):
        h = int(self.evaluate("Math.max(document.body.scrollHeight, 1400)") or 1400)
        h = min(h, 6000)
        self.send("Emulation.setDeviceMetricsOverride", width=1500, height=h,
                  deviceScaleFactor=1, mobile=False)
        data = self.send("Page.captureScreenshot", format="png",
                         captureBeyondViewport=True)["data"]
        with open(path, "wb") as f:
            f.write(base64.b64decode(data))
        print("  screenshot:", os.path.basename(path))


def main():
    proc = subprocess.Popen(
        [EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars",
         "--no-first-run", "--no-default-browser-check",
         f"--remote-debugging-port={PORT}",
         "--remote-allow-origins=*",
         "--user-data-dir=" + os.path.join(HERE, "_edge_profile"),
         "about:blank"])
    try:
        # wait for the debugging endpoint
        ws_url = None
        for _ in range(40):
            try:
                pages = json.load(urllib.request.urlopen(f"http://localhost:{PORT}/json"))
                pg = [p for p in pages if p["type"] == "page"]
                if pg:
                    ws_url = pg[0]["webSocketDebuggerUrl"]
                    break
            except Exception:
                pass
            time.sleep(0.25)
        if not ws_url:
            raise RuntimeError("could not reach Edge devtools")

        d = CDP(ws_url)
        d.send("Page.enable"); d.send("Runtime.enable")

        # ---------- clear any prior stored predictions ----------
        d.goto("dashboard", "!!document.querySelector('table.data tbody tr')")
        d.evaluate("localStorage.removeItem('cropai:recent')")

        # =========================================================
        # TEST 1 — Data Exploration search
        # =========================================================
        print("TEST 1 — exploration search 'Brazil'")
        ok = d.goto("exploration", "!!document.querySelector('input.inp[placeholder^=\"Search\"]')")
        print("  exploration loaded:", ok)
        # type into the search box the way a user would (React-compatible)
        typed = d.evaluate(r"""
          (function(){
            var inp = document.querySelector('input.inp[placeholder^="Search"]');
            if(!inp) return 'NO_INPUT';
            var setter = Object.getOwnPropertyDescriptor(window.HTMLInputElement.prototype,'value').set;
            setter.call(inp,'Brazil');
            inp.dispatchEvent(new Event('input',{bubbles:true}));
            return 'OK';
          })()""")
        print("  type result:", typed)
        time.sleep(1.5)  # debounce (250ms) + fetch
        info = d.evaluate(r"""
          (function(){
            var rows = document.querySelectorAll('table.data tbody tr');
            var foot = document.querySelector('.tbl-foot span');
            var first = rows[0] ? rows[0].innerText.replace(/\s+/g,' ').trim() : '';
            var allBrazil = Array.from(rows).every(r => /Brazil/.test(r.innerText));
            return JSON.stringify({rowCount: rows.length, footer: foot?foot.innerText:'',
                                   firstRow: first, allBrazil: allBrazil});
          })()""")
        print("  ", info)
        d.screenshot(os.path.join(HERE, "search_brazil.png"))

        # =========================================================
        # TEST 2 — make a prediction, then check the dashboard
        # =========================================================
        print("TEST 2 — predict then check dashboard")
        okp = d.goto("predictions", r"""!!Array.from(document.querySelectorAll('button')).find(b=>/Predict Yield/i.test(b.innerText))""")
        print("  predictions loaded:", okp)
        clicked = d.evaluate(r"""
          (function(){
            var btn = Array.from(document.querySelectorAll('button'))
              .find(b => /Predict Yield/i.test(b.innerText));
            if(!btn) return 'NO_BTN';
            btn.click(); return 'CLICKED';
          })()""")
        print("  predict button:", clicked)
        time.sleep(2.0)  # POST /api/predict + history
        stored = d.evaluate("localStorage.getItem('cropai:recent')")
        print("  localStorage cropai:recent:", stored)

        d.goto("dashboard", "!!document.querySelector('table.data tbody tr')")
        dash = d.evaluate(r"""
          (function(){
            var rows = document.querySelectorAll('table.data tbody tr');
            var first = rows[0] ? rows[0].innerText.replace(/\s+/g,' ').trim() : '';
            return JSON.stringify({rowCount: rows.length, firstRow: first});
          })()""")
        print("  dashboard latest predictions:", dash)
        d.screenshot(os.path.join(HERE, "dashboard_after_predict.png"))

    finally:
        try:
            proc.terminate()
        except Exception:
            pass


if __name__ == "__main__":
    main()
