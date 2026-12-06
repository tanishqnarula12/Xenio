import json
import subprocess

cases = {"Hello World": "hello-world", "  Rock & Roll!  ": "rock-roll", "Node.js 22 — Released": "node-js-22-released",
         "a---b": "a-b", "": ""}
script = "const {slugify}=require('./slug');console.log(JSON.stringify(%s.map(slugify)))" % json.dumps(list(cases))
got = json.loads(subprocess.run(["node", "-e", script], capture_output=True, text=True, check=True).stdout)
assert got == list(cases.values()), got
