"""HTTP acceptance through the normal fixture launcher, with no external traffic."""
from base64 import b64encode
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from openpyxl import Workbook

cases = [
    {"localCaseId": f"fixture-{i}", "sourceTicketKey": f"SAMPLE-{i}",
     "remarks": "根因：连接配置指向旧端口\n解决办法：更新连接配置并重启服务",
     "caseStatus": "CONFIRMED_REAL_CASE"} for i in (101, 102)
]
inputs = {"json": json.dumps({"schema": "bigcircle.confirmed-case-export/v1alpha1",
                             "complete": True, "exportedCaseCount": 2, "cases": cases}).encode()}
book = Workbook()
columns = ("localCaseId", "sourceTicketKey", "remarks")
book.active.append(columns)
for row in cases:
    book.active.append([row[key] for key in columns])
with BytesIO() as target:
    book.save(target)
    inputs["xlsx"] = target.getvalue()


def run(kind, data):
    proc = subprocess.Popen([sys.executable, "-B", str(Path(__file__).with_name("run.py"))],
                            stdout=subprocess.PIPE, text=True)
    try:
        url, user, password = proc.stdout.readline().strip().split()
        header = "Basic " + b64encode(f"{user}:{password}".encode()).decode()

        def call(path, body=None, auth=True, origin=None, expected=200):
            headers = {"Origin": origin or url}
            if auth:
                headers["Authorization"] = header
            try:
                with urlopen(Request(url + path, body, headers), timeout=3) as response:
                    assert response.status == expected
                    return response.read()
            except HTTPError as error:
                assert error.code == expected, (path, error.code)
                return error.read()

        call("/", auth=False, expected=401)
        assert b"ONES synthetic Workbench" in call("/")
        assert b"event.isTrusted" in call("/adapter.js")
        call("/api/preview/" + kind, data, origin="https://fixture.invalid", expected=403)
        preview = json.loads(call("/api/preview/" + kind, data))
        assert len(preview["rows"]) == 2
        save = json.dumps({"plan": preview["plan"]}).encode()
        assert json.loads(call("/api/save", save)) == {"saved": 2}
        call("/api/save", save, expected=400)
        readback = json.loads(call("/api/readback"))
        assert all(readback[row["id"]]["rootCause"] == row["desired"] and
                   readback[row["id"]]["revision"] == 1 for row in preview["rows"])
        assert json.loads(call("/api/preview/" + kind, data))["rows"] == []
    finally:
        proc.terminate()
        proc.wait(timeout=5)


if __name__ == "__main__":
    for kind, data in inputs.items():
        run(kind, data)
        print(f"PASS {kind}: authenticated preview, 2 saves, refresh readback, replay rejected")
