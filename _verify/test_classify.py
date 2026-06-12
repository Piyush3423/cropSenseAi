"""Verify the new Classification mode on the Predictions page via CDP."""
import base64, json, subprocess, time, urllib.request, os
import websocket

EDGE = r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"
HERE = os.path.dirname(os.path.abspath(__file__))
PORT = 9223


class CDP:
    def __init__(self, ws): self.ws = websocket.create_connection(ws, max_size=None); self.id = 0
    def send(self, m, **p):
        self.id += 1; i = self.id
        self.ws.send(json.dumps({"id": i, "method": m, "params": p}))
        while True:
            x = json.loads(self.ws.recv())
            if x.get("id") == i:
                if "error" in x: raise RuntimeError(f"{m}: {x['error']}")
                return x.get("result", {})
    def ev(self, e):
        return self.send("Runtime.evaluate", expression=e, returnByValue=True, awaitPromise=True).get("result", {}).get("value")
    def shot(self, path):
        h = min(int(self.ev("Math.max(document.body.scrollHeight,1400)") or 1400), 6000)
        self.send("Emulation.setDeviceMetricsOverride", width=1500, height=h, deviceScaleFactor=1, mobile=False)
        d = self.send("Page.captureScreenshot", format="png", captureBeyondViewport=True)["data"]
        open(path, "wb").write(base64.b64decode(d)); print("  screenshot:", os.path.basename(path))
    def goto(self, hsh, waitjs, t=12):
        self.send("Page.navigate", url=f"http://localhost:5000/?v={int(time.time()*1000)}#{hsh}")
        end = time.time() + t
        while time.time() < end:
            time.sleep(0.4)
            try:
                if self.ev(waitjs): time.sleep(0.8); return True
            except Exception: pass
        return False


def main():
    p = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                          "--no-default-browser-check", f"--remote-debugging-port={PORT}", "--remote-allow-origins=*",
                          "--user-data-dir=" + os.path.join(HERE, "_edge_profile2"), "about:blank"])
    try:
        ws = None
        for _ in range(40):
            try:
                pages = json.load(urllib.request.urlopen(f"http://localhost:{PORT}/json"))
                pg = [x for x in pages if x["type"] == "page"]
                if pg: ws = pg[0]["webSocketDebuggerUrl"]; break
            except Exception: pass
            time.sleep(0.25)
        d = CDP(ws); d.send("Page.enable"); d.send("Runtime.enable")

        ok = d.goto("predictions", r"""!!Array.from(document.querySelectorAll('button')).find(b=>/Classification — category/.test(b.innerText))""")
        print("predictions loaded:", ok)

        # click the Classification toggle
        print("click Classification toggle:", d.ev(r"""(function(){var b=Array.from(document.querySelectorAll('button')).find(b=>/Classification — category/.test(b.innerText));if(!b)return 'NO';b.click();return 'OK';})()"""))
        time.sleep(0.8)
        # confirm classifier options now in the model select
        opts = d.ev(r"""(function(){var s=document.querySelectorAll('select.inp');var last=s[s.length-1];return last?Array.from(last.options).map(o=>o.value).join(' | '):'NO_SELECT';})()""")
        print("classifier dropdown options:", opts)
        # click Classify Yield
        print("click Classify:", d.ev(r"""(function(){var b=Array.from(document.querySelectorAll('button')).find(b=>/Classify Yield/.test(b.innerText));if(!b)return 'NO';b.click();return 'OK';})()"""))
        time.sleep(2.0)
        res = d.ev(r"""(function(){var e=document.querySelector('.result-card .big-metric');return e?e.innerText.trim():'NO_RESULT';})()""")
        print("BINARY result:", res)
        d.shot(os.path.join(HERE, "classify_binary.png"))

        # switch to 3-class then classify again
        d.ev(r"""(function(){var b=Array.from(document.querySelectorAll('button')).find(b=>/Low \/ Med \/ High/.test(b.innerText));if(b)b.click();})()""")
        time.sleep(0.6)
        d.ev(r"""(function(){var b=Array.from(document.querySelectorAll('button')).find(b=>/Classify Yield/.test(b.innerText));if(b)b.click();})()""")
        time.sleep(2.0)
        res3 = d.ev(r"""(function(){var e=document.querySelector('.result-card .big-metric');return e?e.innerText.trim():'NO_RESULT';})()""")
        print("3-CLASS result:", res3)
        d.shot(os.path.join(HERE, "classify_3class.png"))
    finally:
        try: p.terminate()
        except Exception: pass


if __name__ == "__main__":
    main()
